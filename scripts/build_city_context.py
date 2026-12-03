"""Build the offline map context from the project's saved OpenStreetMap extracts."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INPUTS = {
    "madrid_core": (
        "data/raw/madrid_region/madrid_region_main.osm", (-3.90, 40.30, -3.49, 40.58), True,
    ),
    "greater_noida": (
        # Rounded outward from the GNIDA road layer's published WGS84 extent.
        "data/raw/greater_noida.osm", (77.40, 28.34, 77.69, 28.64), False,
    ),
}
ARTERIALS = {"motorway", "trunk", "primary", "secondary", "tertiary"}
NON_ROADS = {"cycleway", "footway", "path", "steps", "track", "proposed", "construction", "platform"}


def tags(element):
    return {tag.attrib["k"]: tag.attrib["v"] for tag in element.iterfind("tag")}


def build(network, relative_path, online_bounds, has_regional_roads):
    osm = ET.parse(ROOT / relative_path).getroot()
    nodes = {
        n.attrib["id"]: [round(float(n.attrib["lon"]), 5), round(float(n.attrib["lat"]), 5)]
        for n in osm.iterfind("node")
    }
    roads, areas, labels = [], [], []
    for way in osm.iterfind("way"):
        values = tags(way)
        path = [nodes[ref] for n in way.iterfind("nd") if (ref := n.attrib["ref"]) in nodes]
        if len(path) < 2:
            continue
        highway = values.get("highway", "")
        if highway and highway not in NON_ROADS:
            category = highway.removesuffix("_link")
            rank = 2 if category in {"motorway", "trunk"} else int(category in ARTERIALS)
            roads.append({"path": path, "rank": rank})
        elif len(path) >= 4 and path[0] == path[-1]:
            water = values.get("natural") == "water" or values.get("waterway") == "riverbank"
            green = (values.get("leisure") in {"garden", "park", "golf_course", "recreation_ground"}
                     or values.get("natural") == "wood" or values.get("landuse") in {"forest", "grass", "meadow"})
            if water or green:
                areas.append({"outline": path, "water": water})
    for node in osm.iterfind("node"):
        values = tags(node)
        label = values.get("name:en") or values.get("name")
        if label and values.get("place") in {"city", "suburb", "neighbourhood"}:
            labels.append({"name": label, "position": nodes[node.attrib["id"]]})

    lon, lat = zip(*(point for road in roads for point in road["path"]), strict=True)
    target = ROOT / "networks" / network / "map_context.json"
    data = {
        "bounds": [min(lon), min(lat), max(lon), max(lat)],
        "onlineBounds": online_bounds,
        "regionalRoads": has_regional_roads,
        "roads": roads,
        "areas": areas,
        "labels": labels,
    }
    target.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"{network}: {len(roads):,} roads and {len(areas):,} green or water areas, {target.stat().st_size:,} bytes")


if __name__ == "__main__":
    for city_id, options in INPUTS.items():
        build(city_id, *options)
