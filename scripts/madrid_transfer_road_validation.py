"""Use Madrid's M-30 detector codes to resolve unused motorway transfer counters."""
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

from scripts.madrid_archive_road_validation import morning_data, write  # noqa: E402
from scripts.madrid_movement_passages import entries  # noqa: E402
from src.data.madrid import _closest_on_shape  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


GUIDE = ("https://datos.madrid.es/FWProjects/egob/Catalogo/Transporte/Trafico/"
         "Ficheros/ManualVisualizaci%C3%B3nUbicaci%C3%B3nDispositivos.pdf")


def highway_role(edge) -> str:
    if edge.getType() == "highway.motorway":
        return "service" if "lateral" in edge.getName().lower() else "main"
    return "connector"


def main() -> None:
    out = ROOT / "reports/madrid_core/completion_checks/archive_road_validation"
    base = out / "protocol.json"
    stations = out / "station_screen.csv"
    registered = json.loads(base.read_text(encoding="utf-8"))
    net_path = ROOT / next(p for p in registered["inputs"] if p.endswith("candidate.net.xml"))
    net = sumolib.net.readNet(str(net_path))
    screened = pd.read_csv(stations).query("unused and not eligible and tipo_elem == 'M30'")
    resolved, reviews = [], []
    for station in screened.itertuples():
        code = re.fullmatch(r"PM([12])\d{3}([34])", str(station.nombre))
        if code is None:
            continue
        incoming, outgoing = ("main", "service") if code[2] == "4" else ("service", "main")
        x, y = net.convertLonLat2XY(station.lon, station.lat)
        options = []
        for edge, _ in net.getNeighboringEdges(x, y, r=12):
            distance, bearing, _ = _closest_on_shape(edge.getShape(), x, y)
            if distance > 12 or not edge.allows("passenger"):
                continue
            in_roles = {highway_role(other) for other in edge.getIncoming()}
            out_roles = {highway_role(other) for other in edge.getOutgoing()}
            # For the eastern M-30 study segment, the exterior heads north and the interior heads south.
            correct_direction = (bearing < 90 or bearing > 270) if code[1] == "2" else 90 < bearing < 270
            matches = (highway_role(edge) == "connector" and in_roles == {incoming} and out_roles == {outgoing}
                       and correct_direction)
            options.append({"edge": edge.getID(), "distance_m": round(distance, 2), "bearing": round(bearing, 1),
                            "in_roles": sorted(in_roles), "out_roles": sorted(out_roles), "matches_code": matches})
        matches = [item for item in options if item["matches_code"]]
        if len(matches) == 1 and matches[0]["edge"] == station.edge:
            resolved.append({"id": station.id, "name": station.nombre, "edge": station.edge})
        reviews.append({"id": station.id, "name": station.nombre, "edges": options})
    archives = [ROOT / "data/raw/madrid/traffic" / f"{month:02d}-2026.zip" for month in range(4, 11)]
    sims = [ROOT / p for p in registered["inputs"] if p.endswith("sim_edgedata.xml")]
    sources = (base, stations, net_path, Path(__file__), *archives, *sims)
    protocol = {"study": "Additional geographically independent check for source-coded M-30 transfers",
                "window": "08:00–09:00 Madrid local time on nonholiday weekdays, April–October 2026",
                "interpretation": "Historical label availability was checked in development; road match uses map topology and code only."
                                  " Times overlap the fit at other roads.",
                "minimum_complete_mornings": registered["minimum_complete_mornings"],
                "station_code_source": GUIDE, "cohort": resolved, "topology_review": reviews,
                "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in sources}}
    write(out / "transfer_protocol.json", protocol)
    if not resolved:
        raise ValueError("No previously excluded detector could be resolved using the transfer nomenclature")
    print(f"Registered {len(resolved)} coded transfer counters", flush=True)
    ids = {r["id"] for r in resolved}
    with ThreadPoolExecutor(max_workers=2) as pool:
        observed = pd.concat(pool.map(lambda archive: morning_data(archive, ids), archives), ignore_index=True)
    observed.to_csv(out / "transfer_mornings.csv", index=False)
    targets = observed.groupby("id").vehicles.agg(complete_mornings="size", observed_vph="median")
    eligible = pd.DataFrame(resolved).join(targets, on="id")
    eligible = eligible[eligible.complete_mornings.ge(protocol["minimum_complete_mornings"])]
    scores = []
    for seed, path in enumerate(sims, start=1):
        if sha256(path) != registered["inputs"][path.relative_to(ROOT).as_posix()]:
            raise ValueError("Frozen simulation output changed")
        rows = eligible.assign(seed=seed, simulated_vph=eligible.edge.map(entries(path)).fillna(0))
        rows["geh"] = geh(rows.simulated_vph, rows.observed_vph)
        scores += rows.to_dict(orient="records")
    results = {"roads_scored": len(eligible), "results": scores, "source": GUIDE}
    write(out / "transfer_evidence.json", results)
    print(json.dumps(results, indent=2), flush=True)


if __name__ == "__main__":
    main()
