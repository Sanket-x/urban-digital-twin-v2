"""Freeze a separate-road check, then read the municipal archives directly."""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import sumolib  # noqa: E402

from scripts.madrid_movement_passages import entries  # noqa: E402
from scripts.madrid_rain_match import HOLIDAYS  # noqa: E402
from scripts.madrid_wide_sensor_fit import training_counts  # noqa: E402
from src.data.madrid import load_locations, match_detectors, read_month  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import clean_measurements, sha256  # noqa: E402


def way(edge: str) -> str:
    """Group splits, opposite directions and generated ramps with their source way."""
    match = re.match(r"^-?(\d+)", edge)
    return match[1] if match else edge


def write(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def morning_data(path: Path, ids: set[int]) -> pd.DataFrame:
    data = read_month(path, ids, chunksize=1_000_000)
    morning = data[data.fecha.dt.hour.eq(8) & data.fecha.dt.dayofweek.lt(5)
                   & ~data.fecha.dt.normalize().isin(HOLIDAYS)]
    clean, _ = clean_measurements(morning, "count")
    valid = clean.dropna(subset=["count"]).assign(day=lambda x: x.fecha.dt.normalize())
    by_day = valid.groupby(["id", "day"])["count"].agg(vehicles="sum", quarters="size").reset_index()
    return by_day[by_day.quarters.eq(4)]


def main() -> None:
    report = ROOT / "reports/madrid_core/completion_checks/archive_road_validation"
    report.mkdir(parents=True, exist_ok=True)
    net_path = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    net = sumolib.net.readNet(str(net_path))
    loc_path = ROOT / "data/raw/madrid/locations/pmed_ubicacion_09-2026.csv"
    milestones = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    sets_path = milestones / "targets/sets.json"
    registered_road_sets = json.loads(sets_path.read_text())
    core = milestones / "network/detectors.csv"
    maps = ROOT / "experiments/madrid/big6/networks/madrid_big/detectors.csv"
    counts = ROOT / "data/processed/madrid_big_counts.parquet"
    prior_inputs = ROOT / "reports/madrid_core/boundary_counter_fit/new_counter_targets.csv"
    temporary = ROOT / "experiments/madrid/edm/aforos_np_core.csv"
    prior_pool = pd.read_csv(maps).dropna(subset=["edge"])
    used = training_counts(pd.read_parquet(counts, columns=["id", "fecha", "count", "valid"]))
    used_id = set(used.id) | set(pd.read_csv(prior_inputs).id)
    used_edges = (set(registered_road_sets["calibration"]) | set(registered_road_sets["validation"])
                  | set(prior_pool.loc[prior_pool.id.isin(used_id), "edge"]) | set(pd.read_csv(prior_inputs).edge)
                  | set(pd.read_csv(temporary).edge.dropna().astype(str)))
    old_core = pd.read_csv(core)
    used_id.update(old_core.loc[old_core.edge.isin(used_edges), "id"])
    used_ways = {way(edge) for edge in used_edges}
    left, bottom, right, top = net.getBoundary()
    x0, y0 = net.convertXY2LonLat(left - 20, bottom - 20)
    x1, y1 = net.convertXY2LonLat(right + 20, top + 20)
    points = match_detectors(net, load_locations(loc_path, (x0, y0, x1, y1)), max_dist=12)
    points["way"] = points.edge.fillna("").map(way)
    points["unused"] = points.edge.notna() & ~points["way"].isin(used_ways) & ~points.id.isin(used_id)
    points["direction_supported"] = points.method.eq("direction_code") | points.candidates.eq(1)
    points["named_movement"] = points.nombre.str.contains(
        r"\b(?:GIRO|FRENTE|IZQUIERDA|DERECHA|RAMAL|LATERAL|CARRIL|CARRILES)\b", case=False, na=False)
    points["eligible"] = points.unused & points.direction_supported & ~points.named_movement
    points.to_csv(report / "station_screen.csv", index=False)
    cohort = points[points.eligible].copy()
    archives = [ROOT / "data/raw/madrid/traffic" / f"{month:02d}-2026.zip" for month in (9, 10)]
    runs = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts"
    simulations = [runs / name / "sim_edgedata.xml" for name in ("retimed", "retimed_seed2", "retimed_seed3")]
    previous = ROOT / "reports/madrid_core/completion_checks/fresh_road_check.json"
    sources = [net_path, loc_path, sets_path, core, maps, counts, prior_inputs, temporary, previous,
               *archives, *simulations, Path(__file__)]
    protocol = {"window": "08:00–09:00 Madrid time, nonholiday weekdays, September–October 2026",
                "comparison": "Frozen typical-hour simulation versus the median complete observed morning for each station",
                "selection": "No used IDs, fitted or scored OSM ways in either direction, or named partial movements. "
                             "Use direction-code matches or a single road within 12 metres. Require one station per directed edge.",
                "minimum_complete_mornings": 8,
                "original_spatial_gate_roads": 29,
                "original_spatial_gate_denominator": 33,
                "frozen_station_keys": sorted(cohort.id.tolist()),
                "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in sources}}
    registration = report / "protocol.json"
    if registration.is_file() and json.loads(registration.read_text(encoding="utf-8")) != protocol:
        raise ValueError("Registered archive validation changed")
    write(registration, protocol)
    print(f"Registered {len(cohort)} stations before reading their counts", flush=True)
    if cohort.empty:
        write(report / "scores.json", {"eligible_stations": 0, "roads_scored": 0, "per_seed": []})
        return
    station_ids = set(cohort.id)
    with ThreadPoolExecutor(max_workers=2) as pool:
        observed = pd.concat(pool.map(lambda path: morning_data(path, station_ids), archives), ignore_index=True)
    observed.to_csv(report / "complete_mornings.csv", index=False)
    observations = observed.groupby("id").vehicles.agg(complete_mornings="size", observed_vph="median")
    targets = cohort.merge(observations, on="id", how="left", validate="one_to_one")
    targets["complete_mornings"] = targets.complete_mornings.fillna(0).astype(int)
    targets["unique_edge"] = ~targets.edge.duplicated(keep=False)
    targets["scored"] = targets.unique_edge & targets.complete_mornings.ge(protocol["minimum_complete_mornings"])
    targets.to_csv(report / "availability.csv", index=False)
    score, rollup = [], []
    for seed, path in enumerate(simulations, start=1):
        flows = pd.Series(entries(path), dtype=float)
        rows = targets[targets.scored][["id", "edge", "nombre", "complete_mornings", "observed_vph"]].copy()
        rows["simulated_vph"] = rows.edge.map(flows).fillna(0)
        rows["geh"] = geh(rows.simulated_vph, rows.observed_vph)
        rows["seed"] = seed
        score.append(rows)
        rollup.append({"seed": seed, "roads_scored": len(rows), "under_geh_5": int(rows.geh.lt(5).sum())})
    pd.concat(score, ignore_index=True).to_csv(report / "road_scores.csv", index=False)
    summary = {"stations_mapped": int(points.edge.notna().sum()), "unused_stations": int(points.unused.sum()),
               "eligible_stations": len(cohort), "roads_scored": int(targets.scored.sum()), "per_seed": rollup}
    write(report / "scores.json", summary)
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
