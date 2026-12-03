"""Prepare additional outside-core counters from the cached official April-July archives."""
from __future__ import annotations

import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sumolib  # noqa: E402
from scipy.spatial import cKDTree  # noqa: E402

from src.data.madrid import DIRECTION_HEADING, _angle_diff, _closest_on_shape, direction_code  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def outside_reference_ids(mapping: pd.DataFrame, core_ids: set[int], core_edges: set[str]) -> set[int]:
    """Exclude physical core roads as well as IDs before any measurement values are extracted."""
    keep = ~mapping.id.isin(core_ids) & mapping.edge.notna() & ~mapping.edge.isin(core_edges)
    return set(mapping.loc[keep, "id"].astype(int))


def morning_rows(chunk: pd.DataFrame, permitted_ids: set[int]) -> pd.DataFrame:
    # Filter IDs first: excluded measurement values never enter the derived dataset.
    chunk = chunk[chunk.id.isin(permitted_ids)].copy()
    hour = chunk.fecha.str.slice(11, 13)
    chunk = chunk[hour.ge("07") & hour.lt("09")].copy()
    chunk["fecha"] = pd.to_datetime(chunk.fecha)
    chunk = chunk[chunk.fecha.dt.dayofweek.lt(5)].copy()
    chunk["count"] = np.where(chunk.intensidad.ge(0), chunk.intensidad / 4.0, np.nan)
    chunk["valid"] = chunk.intensidad.ge(0) & chunk.error.eq("N")
    return chunk[["id", "fecha", "count", "valid"]]


def edge_point_index(edges, spacing: float = 20):
    """Index samples along whole polylines so long edges cannot be missed by a midpoint search."""
    points, owners = [], []
    for i, edge in enumerate(edges):
        shape = np.asarray(edge.getShape(), float)
        for start, end in zip(shape[:-1], shape[1:]):
            count = max(1, int(np.ceil(np.linalg.norm(end - start) / spacing)))
            sample = start + np.arange(count)[:, None] / count * (end - start)
            points.extend(sample)
            owners.extend([i] * count)
        points.append(shape[-1])
        owners.append(i)
    return cKDTree(np.asarray(points)), np.asarray(owners)


def main() -> int:
    folder = ROOT / "reports/madrid_core/citywide_inputs"
    folder.mkdir(parents=True, exist_ok=True)
    net_path = ROOT / "experiments/madrid/edm/region_orig.net.xml"
    location_path = ROOT / "data/raw/madrid/locations/pmed_ubicacion_09-2026.csv"
    core_path = ROOT / "experiments/madrid/milestones/m1_2026-11-03/network/detectors.csv"
    previous_path = ROOT / "reports/madrid_core/regional_prior/detector_mapping.csv"
    archives = [ROOT / f"data/raw/madrid/traffic/{month:02d}-2026.zip" for month in (4, 5, 6, 7)]
    sources = [Path(__file__), ROOT / "src/data/madrid.py", net_path, location_path, core_path,
               previous_path, *archives]
    inputs = {p.relative_to(ROOT).as_posix(): sha256(p) for p in sources}
    evidence_path = folder / "evidence.json"
    if evidence_path.exists():
        saved = json.loads(evidence_path.read_text())
        if saved["inputs"] != inputs:
            raise ValueError("Citywide input provenance changed; use another experiment version")
        if any(sha256(ROOT / name) != digest for name, digest in saved["outputs"].items()):
            raise ValueError("Prepared citywide files changed")
        print("Reusing verified citywide morning inputs", flush=True)
        return 0
    net = sumolib.net.readNet(str(net_path))
    passenger_edges = [edge for edge in net.getEdges() if edge.allows("passenger")]
    spatial_index, point_owners = edge_point_index(passenger_edges)
    locations = pd.read_csv(location_path, sep=";", encoding="latin1")
    core_ids = set(pd.read_csv(core_path).id.astype(int))
    rows = []
    for row in locations.itertuples():
        x, y = net.convertLonLat2XY(row.longitud, row.latitud)
        code = direction_code(row.nombre)
        options = []
        for i in np.unique(point_owners[spatial_index.query_ball_point([x, y], 30)]):
            edge = passenger_edges[i]
            distance, bearing, _ = _closest_on_shape(edge.getShape(), x, y)
            if distance <= 20 and (not code or _angle_diff(bearing, DIRECTION_HEADING[code]) <= 30):
                options.append((distance, edge.getID(), bearing))
        distance, edge, bearing = min(options) if options else (None, None, None)
        rows.append({"id": int(row.id), "edge": edge, "lon": row.longitud, "lat": row.latitud,
                     "edge_bearing": bearing, "distance_m": distance, "name": str(row.nombre),
                     "direction": code, "mapping_verified_in_field": False})
    mapping = pd.DataFrame(rows)
    previous = pd.read_csv(previous_path)
    core_edges = set(mapping.loc[mapping.id.isin(core_ids), "edge"].dropna())
    core_edges.update(previous.loc[previous.core.astype(bool), "regional_edge"].dropna())
    permitted = outside_reference_ids(mapping, core_ids, core_edges)
    if permitted & core_ids:
        raise ValueError("Core IDs entered the outside reference set")
    mapping_path = folder / "detectors.csv"
    mapping.to_csv(mapping_path, index=False)
    print(f"Citywide geometry: {len(locations)} locations; {len(permitted)} eligible outside counters; "
          f"{len(core_edges)} core-associated regional roads excluded", flush=True)
    monthly = []
    for archive_path in archives:
        target = folder / f"{archive_path.stem}_morning.parquet"
        parts = []
        with zipfile.ZipFile(archive_path) as archive:
            csvs = [p for p in archive.infolist() if p.filename.lower().endswith(".csv")]
            if len(csvs) != 1:
                raise ValueError("Expected exactly one official traffic CSV")
            with archive.open(csvs[0]) as stream:
                for chunk in pd.read_csv(stream, sep=";", chunksize=1_000_000,
                                         usecols=["id", "fecha", "intensidad", "error"]):
                    selected = morning_rows(chunk, permitted)
                    if len(selected):
                        parts.append(selected)
        data = pd.concat(parts, ignore_index=True)
        if not data.fecha.dt.month.eq(int(archive_path.stem[:2])).all():
            raise ValueError("Cached source archive contains another month")
        data = data.drop_duplicates(["id", "fecha"])
        data.to_parquet(target, index=False)
        monthly.append(data)
        print(f"Prepared {archive_path.stem}: {len(data):,} permitted morning records", flush=True)
    joined = pd.concat(monthly, ignore_index=True).sort_values(["id", "fecha"])
    if joined.duplicated(["id", "fecha"]).any() or set(joined.id) - permitted:
        raise ValueError("Duplicate or excluded citywide measurement rows")
    raw_path = folder / "morning_counts.parquet"
    joined.to_parquet(raw_path, index=False)
    evidence = {"created_at_utc": datetime.now(timezone.utc).isoformat(), "inputs": inputs,
                "outputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in (mapping_path, raw_path)},
                "city_locations": len(locations), "permitted_outside_ids": len(permitted),
                "excluded_core_ids": len(core_ids), "excluded_core_associated_roads": len(core_edges),
                "rows": len(joined), "days": int(joined.fecha.dt.normalize().nunique()),
                "detectors_with_data": int(joined.id.nunique()), "core_measurements_extracted": False,
                "scope": "Geometry-derived outside-core reference matches, not measured turning volumes",
                "mapping_rule": "Nearest passenger edge within 20m, matching named direction within 30 degrees",
                "limitations": ["Regional network collapses parallel segments", "No movement-level survey added",
                                "Some spatial mappings remain uncertain"], "app_model_replaced": False}
    evidence_path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
