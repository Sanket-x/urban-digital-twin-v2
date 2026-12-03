"""Compare the frozen movement-fit simulations with later observed Madrid weekdays."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from scripts.madrid_rain_match import HOLIDAYS  # noqa: E402
from scripts.madrid_wide_sensor_fit import training_counts  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import clean_measurements, sha256  # noqa: E402


def extra_morning_roads(detectors, excluded_roads, d, folder, runs) -> tuple[dict, list[Path]]:
    """Check additional October counters whose edges and aliases supplied no candidate count labels."""
    wide_net = ROOT / "experiments/madrid/big6/networks/madrid_big/detectors.csv"
    wide_counts = ROOT / "data/processed/madrid_big_counts.parquet"
    auxiliary = ROOT / "reports/madrid_core/boundary_counter_fit/new_counter_targets.csv"
    temporary = ROOT / "experiments/madrid/edm/aforos_np_core.csv"
    excluded_roads = set(excluded_roads) | set(pd.read_csv(auxiliary).edge) | set(pd.read_csv(temporary).edge.dropna())
    wide = pd.read_csv(wide_net).dropna(subset=["edge"])
    used = training_counts(pd.read_parquet(wide_counts, columns=["id", "fecha", "count", "valid"]))
    aliases = set(wide[wide.id.isin(used.id)].edge)
    pool = detectors[~detectors.edge.isin(excluded_roads)].copy()
    pool["wide_alias"] = pool.id.map(wide.drop_duplicates("id").set_index("id").edge)
    pool["eligible"] = pool.wide_alias.notna() & ~pool.wide_alias.isin(aliases)
    observed = d.dropna(subset=["count"]).groupby(["id", "day"])["count"].agg(["sum", "size"]).reset_index()
    observed = observed[observed["size"].eq(4)]
    pool["complete_october_days"] = pool.id.map(observed.groupby("id").day.nunique()).fillna(0).astype(int)
    pool["scored"] = pool.eligible & pool.complete_october_days.ge(8)
    pool.to_csv(folder / "additional_road_eligibility.csv", index=False)
    p = pool[pool.scored][["id", "edge"]]
    targets = observed.merge(p, on="id", validate="many_to_one").groupby("edge")["sum"].median()
    tables, inputs = [], [wide_net, wide_counts, auxiliary, temporary]
    for seed, name in enumerate(("retimed", "retimed_seed2", "retimed_seed3"), 1):
        path = runs / name / "sim_edgedata.xml"
        inputs.append(path)
        prediction = dict.fromkeys(targets.index, 0.)
        for iv in ET.parse(path).getroot().iter("interval"):
            if 3600 <= float(iv.get("begin")) < 7200:
                for e in iv.iter("edge"):
                    eid = e.get("id")
                    if eid in prediction:
                        prediction[eid] += float(e.get("entered", 0)) + float(e.get("departed", 0))
        t = targets.rename("observed_median_vph").to_frame()
        t["simulated_vph"] = t.index.map(prediction)
        t["geh"] = geh(t.simulated_vph, t.observed_median_vph)
        t["seed"] = seed
        tables.append(t.reset_index())
    scores = pd.concat(tables, ignore_index=True)
    scores.to_csv(folder / "additional_road_scores.csv", index=False)
    return {"roads": len(targets), "counter_ids": p.id.tolist(),
            "minimum_complete_october_weekdays_per_counter": 8,
            "passing_per_seed": [int(g.geh.lt(5).sum()) for _, g in scores.groupby("seed")],
            "status": "Small separate-road check, insufficient to confirm the spatial target"}, inputs


def main() -> None:
    folder = ROOT / "reports/madrid_core/october_simulation_check"
    folder.mkdir(parents=True, exist_ok=True)
    m = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    sets_path = m / "targets/sets.json"
    detector_path = m / "network/detectors.csv"
    historic = ROOT / "data/processed/madrid_core_counts.parquet"
    october = ROOT / "data/processed/madrid_core_counts_october.parquet"
    runs = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts"
    score_files = [runs / name / "geh_by_edge.csv" for name in ("retimed", "retimed_seed2", "retimed_seed3")]
    targets_file = m / "targets/targets.csv"
    sources = [Path(__file__), sets_path, detector_path, historic, october, targets_file, *score_files]
    sets = json.loads(sets_path.read_text())
    roads = sorted(sets["validation"])
    p = pd.read_csv(detector_path)[["id", "edge"]].dropna().drop_duplicates()
    historical_counts = training_counts(pd.read_parquet(historic))
    eligibility = p[p.id.isin(historical_counts.id) & p.edge.isin(roads)]
    counts = historical_counts.merge(eligibility, on="id").groupby(["edge", "k"])["median"].mean()
    original = pd.read_csv(targets_file).query("edge in @roads").set_index(["edge", "k"])["count"]
    if len(roads) != 33 or not np.allclose(counts.reindex(original.index), original):
        raise ValueError("Could not reproduce the original detector memberships and counts")
    d = pd.read_parquet(october)
    d = d[d.fecha.dt.dayofweek.lt(5) & d.fecha.dt.hour.eq(8) & ~d.fecha.dt.normalize().isin(HOLIDAYS)].copy()
    d, _ = clean_measurements(d, "count")
    d["day"] = d.fecha.dt.normalize()
    matched = d.merge(eligibility, on="id", validate="many_to_one")
    matched = matched.dropna(subset=["count"])
    a = matched.groupby(["day", "edge", "id"])["count"].agg(["sum", "size"]).reset_index()
    a = a[a["size"].eq(4)]
    complete = a.groupby(["day", "edge"])["sum"].agg(observed_vph="mean", reporting_detectors="size").reset_index()
    complete["required_detectors"] = complete.edge.map(eligibility.groupby("edge").id.nunique())
    complete = complete[complete.reporting_detectors.eq(complete.required_detectors)]
    daily = []
    for seed, path in enumerate(score_files, 1):
        f = pd.read_csv(path).query("edge in @roads")[["edge", "simulated_vph"]]
        if set(f.edge) != set(roads) or f.edge.duplicated().any():
            raise ValueError("Unexpected frozen simulation road set")
        scored = complete.merge(f, on="edge", validate="many_to_one")
        scored["geh"] = geh(scored.simulated_vph, scored.observed_vph)
        scored["pass"] = scored.geh.lt(5)
        scored["seed"] = seed
        daily.append(scored)
    rows = pd.concat(daily, ignore_index=True)
    rows.to_csv(folder / "road_days.csv", index=False)
    rollup = rows.groupby(["seed", "day"]).agg(roads=("edge", "nunique"), passed=("pass", "sum")).reset_index()
    rollup["share_among_complete_roads"] = rollup.passed / rollup.roads
    rollup["meets_original_denominator"] = rollup.roads.eq(33) & rollup.passed.ge(29)
    rollup.to_csv(folder / "daily.csv", index=False)
    seeds = []
    for seed, g in rollup.groupby("seed"):
        seeds.append({"seed": int(seed), "days": len(g), "fully_observed_days": int(g.roads.eq(33).sum()),
                      "minimum_complete_roads": int(g.roads.min()), "maximum_complete_roads": int(g.roads.max()),
                      "min_passing_roads": int(g.passed.min()), "max_passing_roads": int(g.passed.max()),
                      "mean_daily_pass_share": float(g.share_among_complete_roads.mean()),
                      "days_meeting_original_gate": int(g.meets_original_denominator.sum())})
    extra, extra_inputs = extra_morning_roads(p, sets["calibration"] + roads, d, folder, runs)
    report = {"inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in [*sources, *extra_inputs]}, "seeds": seeds,
              "rule": "Same frozen hourly model flow versus October 08:00–09:00 every nonholiday weekday; every registered counter needs four valid quarters",
              "day_specific_simulations": False, "additional_road_check": extra,
              "missingness": "Daily shares use measured roads. The 29/33 gate is eligible only when all 33 have measurements."}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(seeds, indent=2), flush=True)
    print(json.dumps(extra, indent=2), flush=True)


if __name__ == "__main__":
    main()
