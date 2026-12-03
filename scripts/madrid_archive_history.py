"""Extend the pre-registered road cohort to the earlier available archives."""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from scripts.madrid_archive_road_validation import morning_data, write  # noqa: E402
from scripts.madrid_movement_passages import entries  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> None:
    out = ROOT / "reports/madrid_core/completion_checks/archive_road_validation"
    source = out / "protocol.json"
    original = json.loads(source.read_text(encoding="utf-8"))
    stations = pd.read_csv(out / "station_screen.csv").query("eligible")
    ids = set(original["frozen_station_keys"])
    if ids != set(stations.id) or not stations.edge.is_unique:
        raise ValueError("The registered separate-road cohort does not match the station screen")
    sources = [ROOT / "data/raw/madrid/traffic" / f"{month:02d}-2026.zip" for month in range(4, 9)]
    protocol = {"window": "April–October 2026, nonholiday weekdays from 08:00 to 09:00",
                "same_spatial_cohort": sorted(ids), "minimum_complete_mornings": original["minimum_complete_mornings"],
                "independent_in_space_only": True,
                "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in (source, Path(__file__), *sources)}}
    write(out / "early_archive_protocol.json", protocol)
    with ThreadPoolExecutor(max_workers=2) as pool:
        early = list(pool.map(lambda path: morning_data(path, ids), sources))
    late = pd.read_csv(out / "complete_mornings.csv", parse_dates=["day"])
    matched = pd.concat([*early, late], ignore_index=True)
    matched.to_csv(out / "all_archive_mornings.csv", index=False)
    by_station = matched.groupby("id").vehicles.agg(complete_mornings="size", observed_vph="median")
    stations = stations[["id", "edge", "nombre"]].merge(by_station, on="id", how="left", validate="one_to_one")
    stations["complete_mornings"] = stations.complete_mornings.fillna(0).astype(int)
    stations["meets_observation_threshold"] = stations.complete_mornings.ge(protocol["minimum_complete_mornings"])
    stations.to_csv(out / "all_archive_availability.csv", index=False)
    used = stations[stations.meets_observation_threshold]
    scores = []
    for seed, path in enumerate([p for p in original["inputs"] if p.endswith("sim_edgedata.xml")], start=1):
        if sha256(ROOT / path) != original["inputs"][path]:
            raise ValueError("Frozen simulation changed before the early-period comparison")
        if not used.empty:
            rows = used.copy()
            rows["seed"] = seed
            rows["simulated_vph"] = rows.edge.map(entries(ROOT / path)).fillna(0)
            rows["geh"] = geh(rows.simulated_vph, rows.observed_vph)
            scores.append(rows)
    if scores:
        pd.concat(scores, ignore_index=True).to_csv(out / "all_archive_road_scores.csv", index=False)
    evidence = {"stations": len(stations), "roads_scored": len(used),
                "passing_roads_per_seed": [int(rows.geh.lt(5).sum()) for rows in scores],
                "complete_mornings_by_station": {str(r.id): r.complete_mornings for r in stations.itertuples()}}
    write(out / "all_archive_evidence.json", evidence)
    print(json.dumps(evidence), flush=True)


if __name__ == "__main__":
    main()
