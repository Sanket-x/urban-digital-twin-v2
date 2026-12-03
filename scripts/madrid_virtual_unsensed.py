"""Evaluate proxy forecasts at October detectors with their entire local series withheld."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sumolib  # noqa: E402

from scripts.madrid_october_confirm import unambiguous_clock_rows  # noqa: E402
from src.data.madrid import read_month  # noqa: E402
from src.experiments.madrid_validation import clean_measurements, sha256  # noqa: E402

MAX_METRES = 1000
MIN_SENSORS = 2


def neighbour_links(spatial: pd.DataFrame, reference: set[int], target: set[int], metric: str) -> pd.DataFrame:
    refs = spatial[spatial.id.isin(reference)].copy()
    rows = []
    for t in spatial[spatial.id.isin(target)].itertuples(index=False):
        options = refs[(refs.osm_way != t.osm_way) & (refs.road_class == t.road_class)].copy()
        if pd.isna(t.edge_bearing):
            continue
        delta = (options.edge_bearing - t.edge_bearing + 180) % 360 - 180
        options = options[delta.abs().le(70)].copy()
        options["metres"] = 111195 * np.hypot(options.lat - t.lat, (options.lon - t.lon) * np.cos(np.deg2rad(t.lat)))
        options = (options[options.metres.le(MAX_METRES)].sort_values(["metres", "id"])
                   .drop_duplicates("osm_way").head(3))
        if len(options) < MIN_SENSORS:
            continue
        for r in options.itertuples(index=False):
            rows.append({"target": t.id, "reference": r.id, "metres": r.metres,
                         "weight": 1 / max(r.metres, 100), "scaling": t.lanes / r.lanes if metric == "count" else 1.})
    return pd.DataFrame(rows, columns=["target", "reference", "metres", "weight", "scaling"])


def profile_at(profile: pd.Series, ids: pd.Series, times: pd.Series) -> np.ndarray:
    keys = pd.MultiIndex.from_arrays([ids, times.dt.weekday, times.dt.hour * 60 + times.dt.minute])
    return profile.reindex(keys).to_numpy()


def main() -> None:
    folder = ROOT / "reports/madrid_core/completion_checks"
    folder.mkdir(parents=True, exist_ok=True)
    core_path = ROOT / "data/processed/madrid_core_counts.parquet"
    oct_path = ROOT / "data/processed/madrid_core_counts_october.parquet"
    archive = ROOT / "data/raw/madrid/traffic/10-2026.zip"
    wide = ROOT / "experiments/madrid/big6/networks/madrid_big"
    mapping, net_path = wide / "detectors.csv", wide / "network.net.xml"
    d = pd.read_csv(mapping).dropna(subset=["edge", "edge_type"]).drop_duplicates("id")
    d = d[~d.nombre.fillna("").str.contains(r"\bgiro\b", case=False, regex=True)].copy()
    d["osm_way"] = d.edge.str.lstrip("-").str.split("#").str[0].str.split("-").str[0]
    d["road_class"] = d.edge_type.str.removeprefix("highway.").str.split("_").str[0]
    net = sumolib.net.readNet(str(net_path))
    d["lanes"] = d.edge.map(lambda e: net.getEdge(e).getLaneNumber())
    history = pd.read_parquet(core_path)
    original_ids = set(history.id)
    # The original cohort alone supplies predictors. Every other site's October data is labels only.
    reference_early = history[history.fecha.lt("2026-08-01")].copy()
    reference_oct, _ = unambiguous_clock_rows(pd.read_parquet(oct_path))
    potential = set(d.id) - original_ids
    protocol = {"constraints": "Only original instrumented roads supply history and live inputs; different OSM ways, similar heading/road class, at least two nearby donor OSM ways",
                "model": "Inverse-distance weighted donor forecasts; fixed 0.65 damping of donor's current deviation from its historical profile",
                "limit_metres": MAX_METRES, "minimum_donors": MIN_SENSORS,
                "targets_used_only_as_labels": True, "test": "October 2026 at withheld wide-network detector sites",
                "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in (core_path, oct_path, archive, mapping, net_path, Path(__file__))}}
    (folder / "unsensed_protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    truth, _ = unambiguous_clock_rows(read_month(archive, potential, chunksize=1_000_000))
    if set(truth.id) & original_ids:
        raise ValueError("Detector data leak into the independent target cohort")
    scores, all_links = [], []
    for metric in ("count", "ocupacion", "vmed"):
        donor_hist, _ = clean_measurements(reference_early, metric)
        donor_live, _ = clean_measurements(reference_oct, metric)
        target_oct, _ = clean_measurements(truth, metric)
        donor_hist = donor_hist.dropna(subset=[metric])
        donor_live = donor_live.dropna(subset=[metric]).copy()
        target_oct = target_oct.dropna(subset=[metric])
        links = neighbour_links(d, set(donor_live.id) & set(donor_hist.id), set(target_oct.id), metric)
        all_links.append(links.assign(metric=metric))
        availability = target_oct.id.nunique()
        profile_data = donor_hist.assign(weekday=donor_hist.fecha.dt.weekday, clock=donor_hist.fecha.dt.hour * 60 + donor_hist.fecha.dt.minute)
        profile = profile_data.groupby(["id", "weekday", "clock"])[metric].median()
        now_profile = profile_at(profile, donor_live.id, donor_live.fecha)
        for h in (15, 30):
            if links.empty:
                scores.append({"metric": metric, "ahead": h, "supported_detectors": 0, "eligible_wide_detectors": availability})
                continue
            target_time = donor_live.fecha + pd.Timedelta(minutes=h)
            donors = donor_live.rename(columns={"id": "reference"}).assign(target_time=target_time)
            donors["forecast"] = np.clip(profile_at(profile, donor_live.id, target_time) + .65 * (donor_live[metric] - now_profile),
                                         0, 100 if metric == "ocupacion" else None)
            combined = donors.merge(links, on="reference")
            combined = combined.dropna(subset=["forecast"])
            combined["weighted_forecast"] = combined.forecast * combined.scaling * combined.weight
            combined["weighted_persistence"] = combined[metric] * combined.scaling * combined.weight
            g = combined.groupby(["target", "target_time"]).agg(donor_count=("reference", "size"), weight=("weight", "sum"),
                forecast=("weighted_forecast", "sum"), persistence=("weighted_persistence", "sum")).reset_index()
            x = g[g["donor_count"].ge(MIN_SENSORS)].merge(target_oct[["id", "fecha", metric]],
                    left_on=["target", "target_time"], right_on=["id", "fecha"], validate="one_to_one")
            if x.empty:
                scores.append({"metric": metric, "ahead": h, "supported_detectors": 0, "eligible_wide_detectors": availability})
                continue
            fa, pa = ((x[column] / x.weight - x[metric]).abs().mean() for column in ("forecast", "persistence"))
            row = {"metric": metric, "ahead": h, "rows": len(x), "supported_detectors": int(x.target.nunique()),
                   "eligible_wide_detectors": availability, "forecast_mae": float(fa), "neighbour_persistence_mae": float(pa),
                   "reduction_pct": 100 * float(1 - fa / pa)}
            scores.append(row)
            print(row, flush=True)
    pd.concat(all_links, ignore_index=True).to_csv(folder / "unsensed_donors.csv", index=False)
    (folder / "unsensed_forecast.json").write_text(json.dumps({"design": protocol, "results": scores}, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
