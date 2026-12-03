"""Update the survey route prior with the full city's cached counters outside the core.

Neither the 131 local calibration counts nor the 33 held-out counts fit or select this regional stage.
It estimates route weights; cached free-flow timestamps are not measured vehicle trajectories.
"""
from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sumolib  # noqa: E402
from scipy.sparse import csr_matrix  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from scripts.madrid_wide_sensor_fit import training_counts  # noqa: E402
from src.data.madrid import _angle_diff, _closest_on_shape  # noqa: E402
from scripts.madrid_sparse_route_fit import fit_entropy_routes  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.experiments.regional_prior import survey_point_metadata, window_entries  # noqa: E402


def main() -> int:
    folder = ROOT / "reports/madrid_core/citywide_prior"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    region_path = ROOT / "experiments/madrid/edm/region_orig.net.xml"
    routes_path = ROOT / "experiments/madrid/edm/prior_v1/region_routes.rou.xml"
    points_path = ROOT / "experiments/madrid/edm/prior_v3/prior_trips.csv"
    survey_path, zones_path = ROOT / "data/raw/edm2018/viajes.parquet", ROOT / "data/raw/edm2018/ZT1259.geojson"
    wide_path = ROOT / "reports/madrid_core/citywide_inputs/detectors.csv"
    core_path = m / "network/detectors.csv"
    raw_path = ROOT / "reports/madrid_core/citywide_inputs/morning_counts.parquet"
    prior_path = m / "demand/edm2018_prior_pool.rou.xml"
    files = [Path(__file__), ROOT / "src/experiments/regional_prior.py", ROOT / "scripts/madrid_sparse_route_fit.py",
             ROOT / "scripts/madrid_citywide_inputs.py", ROOT / "reports/madrid_core/citywide_inputs/evidence.json",
             ROOT / "scripts/madrid_wide_sensor_fit.py", ROOT / "src/data/madrid.py", region_path, routes_path,
             points_path, survey_path, zones_path, wide_path, core_path, raw_path, prior_path]
    protocol = {"registered_at_utc": datetime.now(timezone.utc).isoformat(),
                "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in files},
                "regional_labels": "Only 08:00-09:00 April-July weekday counts outside all core detector IDs",
                "exclusion": "Also exclude any regional edge matched to any core detector, before count aggregation",
                "geometry": "Same original OSM way; <=20m from shape; <=30deg from wide-network direction",
                "coarse_group_quality": "Exclude an external group if range/mean of its counter hourly targets exceeds 0.5",
                "survey_samples": 5, "metadata_check": "All saved pt/trip/weight records must match exactly",
                "routing_time_assumption": "Cached regional free-flow exit timestamps, not measured journey times",
                "KL_candidates": [.003, .03, .3], "selection": "3-fold outside-region-road GEH share, then MAE; seed 11",
                "OD_multiplier_bounds": [.2, 5], "core_prior_total_weight_preserved": True,
                "local_counts_fit_or_select": False, "heldout_counts_fit_or_select": False,
                "simulated": False, "app_model_replaced": False}
    pfile = folder / "protocol.json"
    if pfile.exists():
        saved = json.loads(pfile.read_text())
        if saved["inputs"] != protocol["inputs"]:
            raise ValueError("Registered regional-prior inputs changed")
        protocol = saved
    else:
        pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    zones = {f["properties"]["ZT1259"] for f in json.loads(zones_path.read_text())["features"]}
    points = survey_point_metadata(pd.read_parquet(survey_path), zones)
    known = pd.read_csv(points_path)
    recovered = points.reindex(known.pt)
    if recovered.isna().any().any() or not np.array_equal(recovered.trip, known.trip) or not np.allclose(recovered.w, known.w, atol=1e-10):
        raise ValueError("Cached regional route sampling provenance cannot be recovered exactly")
    print(f"Verified sampling metadata for all {len(known)} cached core-crossing records", flush=True)
    net = sumolib.net.readNet(str(region_path))
    by_way = defaultdict(list)
    for edge in net.getEdges():
        if not edge.allows("passenger"):
            continue
        aliases = set()
        for lane in edge.getLanes():
            aliases.update(lane.getParam("origId", "").split())
        match = re.match(r"-?(\d+)", edge.getID())
        if match:
            aliases.add(match[1])
        for alias in aliases:
            by_way[alias.lstrip("-")].append(edge)
    wide, core = pd.read_csv(wide_path), pd.read_csv(core_path)
    core_ids = set(core.id)
    mapping = []
    for row in wide.itertuples():
        match = re.match(r"-?(\d+)", str(row.edge))
        candidates = []
        if match and np.isfinite(row.edge_bearing):
            x, y = net.convertLonLat2XY(row.lon, row.lat)
            for edge in by_way.get(match[1], []):
                distance, bearing, _ = _closest_on_shape(edge.getShape(), x, y)
                if distance <= 20 and _angle_diff(bearing, row.edge_bearing) <= 30:
                    candidates.append((distance, edge.getID()))
        distance, eid = min(candidates) if candidates else (None, None)
        mapping.append({"id": int(row.id), "regional_edge": eid, "distance_m": distance, "core": int(row.id) in core_ids})
    mapped = pd.DataFrame(mapping)
    mapped.to_csv(folder / "detector_mapping.csv", index=False)
    core_edges = set(mapped.loc[mapped.core, "regional_edge"].dropna())
    permitted = mapped[~mapped.core & mapped.regional_edge.notna() & ~mapped.regional_edge.isin(core_edges)].copy()
    if set(permitted.id) & core_ids:
        raise ValueError("Core detector IDs entered regional references")
    raw = pd.read_parquet(raw_path, columns=["id", "fecha", "count", "valid"])
    per_det = training_counts(raw)
    measured = per_det[per_det.k.between(4, 7)].groupby("id")["median"].sum().rename("hourly_vph")
    permitted["hourly_vph"] = permitted.id.map(measured)
    permitted = permitted.dropna(subset=["hourly_vph"])
    groups = permitted.groupby("regional_edge").hourly_vph.agg(["mean", "min", "max", "size"])
    consistent = (groups["max"] - groups["min"]) / groups["mean"].clip(lower=25) <= .5
    groups = groups[consistent].copy()
    edges = sorted(groups.index)
    ei = {e: i for i, e in enumerate(edges)}
    y = groups.reindex(edges)["mean"].to_numpy(float)
    if len(edges) < 30:
        raise ValueError("Too few separate outside roads for the registered regional experiment")
    permitted = permitted[permitted.regional_edge.isin(edges)]
    permitted.to_csv(folder / "outside_references.csv", index=False)
    print(f"Regional fit: {len(edges)} outside roads from {len(permitted)} counters; all core-matched edges excluded", flush=True)
    rr, cc, point_ids, q = [], [], [], []
    for _, vehicle in ET.iterparse(routes_path, events=["end"]):
        if vehicle.tag != "vehicle":
            continue
        pt = int(vehicle.get("id"))
        if pt not in points.index:
            raise ValueError("Unknown regional point ID")
        route = vehicle.find("route")
        rows = window_entries(route.get("edges").split(), np.fromstring(route.get("exitTimes"), sep=" "),
                              float(vehicle.get("depart")), ei)
        j = len(point_ids)
        rr.extend(rows)
        cc.extend([j] * len(rows))
        point_ids.append(pt)
        q.append(float(points.at[pt, "w"]))
        vehicle.clear()
    q = np.asarray(q)
    matrix = csr_matrix((np.ones(len(rr)), (rr, cc)), shape=(len(edges), len(q)))
    if (np.asarray(matrix.sum(axis=1)).ravel() == 0).any():
        # No unsupported observation is silently deleted to improve the regional score.
        print("Some outside roads have no survey-route support; they remain in regional CV and scoring", flush=True)
    folds = np.random.default_rng(11).permutation(np.arange(len(edges)) % 3)

    def fit(indices, lam):
        a, target = matrix[indices], y[indices]
        variance = np.maximum(target, 25)
        pq = a @ q
        scale = np.sum(pq * target / variance) / max(np.sum(pq ** 2 / variance), 1e-9)
        q0 = np.maximum(q * scale, 1e-6)
        x, d = fit_entropy_routes(a, target, variance, q0, lam)
        return x, d, q0

    def cv_regularization(lam):
        pred, diagnostic = np.zeros(len(y)), []
        for k in range(3):
            x, d, _ = fit(np.flatnonzero(folds != k), lam)
            test = np.flatnonzero(folds == k)
            pred[test] = matrix[test] @ x
            diagnostic.append(d)
        result = {"KL_weight": lam, "geh_lt5_share": float((geh(pred, y) < 5).mean()),
                  "mae_vph": float(np.abs(pred - y).mean()), "all_folds_converged": all(d["success"] for d in diagnostic),
                  "fold_diagnostics": diagnostic}
        print(f"Outside-road CV lambda={lam}: GEH pass {result['geh_lt5_share']:.1%}, MAE {result['mae_vph']:.1f}", flush=True)
        return result

    cv_results = []
    with threadpool_limits(limits=1), ThreadPoolExecutor(max_workers=2) as executor:
        for f in as_completed([executor.submit(cv_regularization, lam) for lam in protocol["KL_candidates"]]):
            cv_results.append(f.result())
            (folder / "checkpoint.json").write_text(json.dumps(cv_results, indent=2), encoding="utf-8")
    eligible = [r for r in cv_results if r["all_folds_converged"]]
    if not eligible:
        raise ValueError("Regional fit has no fully converged candidate")
    selected = min(eligible, key=lambda r: (-r["geh_lt5_share"], r["mae_vph"]))
    (folder / "selection.json").write_text(json.dumps(selected, indent=2), encoding="utf-8")
    with threadpool_limits(limits=2):
        x, diagnostic, q0 = fit(np.arange(len(edges)), selected["KL_weight"])
    if not diagnostic["success"]:
        raise ValueError("Selected regional fit did not converge")
    weights = pd.DataFrame({"pt": point_ids, "survey_weight": q, "scaled_prior": q0, "estimated_weight": x})
    weights["multiplier"] = np.clip(x / q0, .2, 5)
    weights.to_parquet(folder / "regional_point_weights.parquet", index=False)
    ratios = weights.set_index("pt").multiplier
    local = known[known.t_in.between(25200, 32400)].copy()
    local["multiplier"] = local.pt.map(ratios).fillna(1.)
    local["new_weight"] = local.w * local.multiplier
    od = local.groupby(["src", "dst"])[["w", "new_weight"]].sum()
    od["multiplier"] = od.new_weight / od.w.clip(lower=1e-9)
    od.reset_index().to_csv(folder / "local_OD_multipliers.csv", index=False)
    tree = ET.parse(prior_path)
    route_elements = list(tree.getroot().iter("route"))
    old, adjusted, matched = [], [], []
    for route in route_elements:
        tokens = route.get("edges").split()
        weight = float(route.get("probability", 1))
        key = (tokens[0], tokens[-1])
        old.append(weight)
        adjusted.append(weight * (float(od.loc[key, "multiplier"]) if key in od.index else 1.))
        matched.append(key in od.index)
    old, adjusted = np.asarray(old), np.asarray(adjusted)
    adjusted *= old.sum() / adjusted.sum()
    for route, value in zip(route_elements, adjusted):
        route.set("probability", f"{value:.9f}")
    adjusted_path = folder / "updated_survey_prior.rou.xml"
    tree.write(adjusted_path, encoding="utf-8", xml_declaration=True)
    predicted = matrix @ x
    pd.DataFrame({"regional_edge": edges, "observed_vph": y, "estimated_vph": predicted,
                  "geh": geh(predicted, y)}).to_csv(folder / "outside_fitted_counts.csv", index=False)
    evidence = {"protocol": protocol, "known_metadata_records_verified": len(known),
                "outside_reference_counters": len(permitted), "outside_reference_roads": len(edges),
                "excluded_core_detector_ids": len(core_ids), "excluded_core_matched_regional_edges": len(core_edges),
                "regional_sampled_trips": len(q), "outside_cv": cv_results, "selected": selected, "fit": diagnostic,
                "matched_local_prior_weight_share": float(old[matched].sum() / old.sum()),
                "prior_total_weight_before": float(old.sum()), "prior_total_weight_after": float(adjusted.sum()),
                "local_prior_sha256": sha256(adjusted_path), "simulated": False, "app_model_replaced": False,
                "limitations": ["2018 survey support remains", "Regional passage times are free-flow estimates",
                                "Long regional edges approximate counter positions", "Local validation still required"]}
    (folder / "evidence.json").write_text(json.dumps(evidence, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"outside_roads": len(edges), "selected": selected["KL_weight"],
                      "matched_prior_weight": evidence["matched_local_prior_weight_share"]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
