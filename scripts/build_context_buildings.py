"""Cache real building footprints around the two traffic study areas."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import load_config  # noqa: E402
from src.data.osm import download_osm  # noqa: E402
from src.data.pois import _centroid, _inside, extract_buildings  # noqa: E402

AREAS = {
    "madrid_core": ("config/madrid.yaml", "madrid_places/madrid_context_places.osm", (-3.698, 40.433, -3.643, 40.473)),
    "greater_noida": ("config/default.yaml", "greater_noida_context_places.osm", (77.475, 28.438, 77.555, 28.507)),
}
OVERPASS = "https://overpass-api.de/api/interpreter"


def build(city: str, download: bool) -> None:
    config_file, extract, bounds = AREAS[city]
    cfg = load_config(ROOT / config_file)
    context_source = ROOT / "data" / "raw" / extract
    if download:
        download_osm(bounds, context_source, OVERPASS, timeout=40, places=True)

    has_wider_extract = context_source.is_file()
    source = context_source if has_wider_extract else (cfg.study_area.places_osm or cfg.study_area.raw_osm)
    result = extract_buildings(source, bounds)
    result["features"] = [
        f for f in result["features"]
        if not _inside(*_centroid(f["geometry"]["coordinates"][0]), cfg.study_area.bbox)
    ]
    result["coverage"] = "surrounding extract" if has_wider_extract else "edges of the saved study extract"

    output = cfg.network_dir(city) / "context_buildings.geojson"
    temporary = output.with_suffix(".geojson.tmp")
    temporary.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    temporary.replace(output)
    print(f"{city}: {len(result['features']):,} exterior footprints from {result['coverage']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("city", nargs="?", choices=AREAS, help="city to update (defaults to both)")
    parser.add_argument("--download", action="store_true", help="refresh the surrounding OpenStreetMap extract")
    options = parser.parse_args()
    for network in (options.city,) if options.city else AREAS:
        build(network, options.download)
