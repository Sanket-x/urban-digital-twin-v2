"""OpenStreetMap acquisition and clipping.

Road network data (c) OpenStreetMap contributors, available under the Open
Database License (ODbL 1.0): https://www.openstreetmap.org/copyright

The OSM API ``map`` call returns every way that touches the bounding box in
full, so roads can extend kilometres beyond the requested study area. We
therefore clip the extract to the bounding box: each road is split into the
maximal runs of consecutive nodes that lie inside the box.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

log = logging.getLogger(__name__)

USER_AGENT = "urban-digital-twin-capstone/1.0 (academic, non-commercial)"

# Overpass filters for the 3D map and the named places (the road extract has neither)
PLACES_FILTERS = ('way["building"]', 'relation["building"]', 'way["building:part"]',
                  'nwr["amenity"~"^(hospital|school|college|university|marketplace)$"]', 'nwr["shop"="mall"]',
                  'nwr["railway"="station"]', 'nwr["station"="subway"]', 'nwr["public_transport"="station"]')


def download_osm(bbox: tuple[float, float, float, float], out_path: Path, api_url: str,
                 timeout: int = 180, places: bool = False) -> dict:
    """Download raw OSM XML for ``bbox`` and write provenance metadata next to it.

    ``api_url`` may be the OSM API ``map`` call or an Overpass interpreter URL. Overpass returns only
    roads (all highway ways and their nodes), which keeps dense city centres below the OSM API's
    50,000-node limit; with ``places`` it returns buildings and named places instead.
    """
    lon0, lat0, lon1, lat1 = bbox
    if places and "overpass" not in api_url:
        raise ValueError("the places extract needs an Overpass interpreter URL")
    if "overpass" in api_url:
        b = f"({lat0},{lon0},{lat1},{lon1})"
        # roads plus turn restrictions (no left turn, only straight on, ...); clip_osm keeps a restriction only
        # when all its members survive the clipping
        filters = PLACES_FILTERS if places else ('way["highway"]', 'relation["type"="restriction"]')
        query = f"[out:xml][timeout:{timeout}];({''.join(f + b + ';' for f in filters)});(._;>;);out body;"
        url = api_url
        log.info("Downloading OSM roads via Overpass: %s", bbox)
        req = urllib.request.Request(api_url, data=urllib.parse.urlencode({"data": query}).encode(),
                                     headers={"User-Agent": USER_AGENT})
    else:
        url = f"{api_url}?bbox={lon0},{lat0},{lon1},{lat1}"
        log.info("Downloading OSM extract: %s", url)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (fixed https URL)
        data = resp.read()
    if not data.lstrip().startswith(b"<?xml") or b"<osm" not in data[:2000]:
        raise RuntimeError("OSM API did not return OSM XML (server error or rate limit)")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    meta = {
        "source": ("Overpass API (buildings and places)" if places else "Overpass API (highway ways)")
        if "overpass" in api_url else "OpenStreetMap API v0.6 map call",
        "url": url,
        "bbox_lon_lat": list(bbox),
        "downloaded_utc": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "bytes": len(data),
        "license": "ODbL 1.0 - (c) OpenStreetMap contributors - https://www.openstreetmap.org/copyright",
    }
    out_path.with_suffix(".source.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def _inside(lon: float, lat: float, bbox) -> bool:
    return bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]


def clip_osm(in_path: Path, out_path: Path, bbox: tuple[float, float, float, float],
             highway_types: tuple[str, ...] | None = None) -> dict:
    """Clip an OSM XML file to ``bbox`` keeping only (optionally filtered) highways.

    Returns statistics about the clipping. Turn-restriction relations are kept
    only if all their members survive clipping.
    """
    root = ET.parse(in_path).getroot()
    nodes: dict[str, ET.Element] = {}
    inside: set[str] = set()
    for n in root.iter("node"):
        nid = n.get("id")
        nodes[nid] = n
        if _inside(float(n.get("lon")), float(n.get("lat")), bbox):
            inside.add(nid)

    out_root = ET.Element("osm", {"version": "0.6", "generator": "urban-digital-twin clip_osm",
                                  "copyright": "OpenStreetMap and contributors",
                                  "attribution": "http://www.openstreetmap.org/copyright",
                                  "license": "http://opendatacommons.org/licenses/odbl/1-0/"})
    ET.SubElement(out_root, "bounds", {"minlon": str(bbox[0]), "minlat": str(bbox[1]),
                                       "maxlon": str(bbox[2]), "maxlat": str(bbox[3])})
    kept_ways: list[ET.Element] = []
    used_nodes: set[str] = set()
    way_ids: set[str] = set()
    stats = {"ways_in": 0, "ways_out": 0, "ways_split": 0, "nodes_out": 0, "restrictions_out": 0}

    for w in root.iter("way"):
        tags = {t.get("k"): t.get("v") for t in w.findall("tag")}
        hw = tags.get("highway")
        if hw is None or (highway_types is not None and hw not in highway_types):
            continue
        stats["ways_in"] += 1
        refs = [nd.get("ref") for nd in w.findall("nd")]
        runs: list[list[str]] = []
        cur: list[str] = []
        for r in refs:
            if r in inside:
                cur.append(r)
            else:
                if len(cur) >= 2:
                    runs.append(cur)
                cur = []
        if len(cur) >= 2:
            runs.append(cur)
        if len(runs) > 1:
            stats["ways_split"] += 1
        for k, run in enumerate(runs):
            # First run keeps the original id so restrictions still match;
            # further runs get a derived (unique) numeric id.
            wid = w.get("id") if k == 0 else str(int(w.get("id")) * 1000 + k)
            nw = ET.Element("way", {"id": wid, "version": w.get("version", "1")})
            for r in run:
                ET.SubElement(nw, "nd", {"ref": r})
                used_nodes.add(r)
            for t in w.findall("tag"):
                ET.SubElement(nw, "tag", {"k": t.get("k"), "v": t.get("v")})
            kept_ways.append(nw)
            way_ids.add(wid)

    for nid in sorted(used_nodes, key=int):
        out_root.append(nodes[nid])
    out_root.extend(kept_ways)
    for rel in root.iter("relation"):
        tags = {t.get("k"): t.get("v") for t in rel.findall("tag")}
        if tags.get("type") != "restriction":
            continue
        ok = all((m.get("type") == "way" and m.get("ref") in way_ids) or
                 (m.get("type") == "node" and m.get("ref") in used_nodes)
                 for m in rel.findall("member"))
        if ok:
            out_root.append(rel)
            stats["restrictions_out"] += 1

    stats["ways_out"] = len(kept_ways)
    stats["nodes_out"] = len(used_nodes)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(out_root).write(out_path, encoding="utf-8", xml_declaration=True)
    return stats


def fill_lanes_from_street(in_path: Path, out_path: Path) -> dict:
    """Copy a missing ``lanes`` tag from other segments of the same street.

    A way without ``lanes`` gets the most common value of the ways with the same name, road class and
    ``oneway`` tag (OSM ``lanes`` counts both directions, so one-way and two-way segments are kept apart).
    Without such a segment, netconvert's type default (usually 1 lane per direction) is used as before.
    The filled ways are tagged ``udt:lanes_inferred=yes``.
    """
    from collections import Counter, defaultdict

    tree = ET.parse(in_path)
    ways = [w for w in tree.getroot().iter("way") if any(t.get("k") == "highway" for t in w.iter("tag"))]

    def tags(w):
        return {t.get("k"): t.get("v") for t in w.iter("tag")}

    ref: dict = defaultdict(Counter)
    for w in ways:
        t = tags(w)
        if "lanes" in t and t.get("name"):
            ref[(t["name"], t["highway"], t.get("oneway", "no"))][t["lanes"]] += 1
    filled = 0
    for w in ways:
        t = tags(w)
        key = (t.get("name"), t.get("highway"), t.get("oneway", "no"))
        if "lanes" not in t and t.get("name") and key in ref:
            ET.SubElement(w, "tag", {"k": "lanes", "v": ref[key].most_common(1)[0][0]})
            ET.SubElement(w, "tag", {"k": "udt:lanes_inferred", "v": "yes"})
            filled += 1
    tree.write(out_path, encoding="utf-8", xml_declaration=True)
    return {"ways": len(ways), "lanes_filled_from_same_street": filled}


def osm_tag_summary(path: Path) -> dict:
    """Summarise attribute completeness of road ways (used in the dataset inventory)."""
    root = ET.parse(path).getroot()
    total = 0
    counts = {"lanes": 0, "maxspeed": 0, "oneway": 0, "name": 0}
    types: dict[str, int] = {}
    signals = sum(1 for n in root.iter("node") for t in n.findall("tag")
                  if t.get("k") == "highway" and t.get("v") == "traffic_signals")
    for w in root.iter("way"):
        tags = {t.get("k"): t.get("v") for t in w.findall("tag")}
        if "highway" not in tags:
            continue
        total += 1
        types[tags["highway"]] = types.get(tags["highway"], 0) + 1
        for k in counts:
            counts[k] += int(k in tags)
    return {"road_ways": total, "by_type": dict(sorted(types.items(), key=lambda kv: -kv[1])),
            "tag_coverage": {k: (v / total if total else 0.0) for k, v in counts.items()},
            "traffic_signal_nodes": signals}
