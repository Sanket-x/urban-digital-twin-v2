"""Points of interest and building footprints from the raw OpenStreetMap extract.

Data (c) OpenStreetMap contributors, ODbL 1.0.

* ``pois.json``           named hospitals, schools, colleges, malls, the India
                          Expo Mart and metro stations inside the study box,
                          each linked to the nearest drivable road edges (used
                          for demand events, the ambulance corridor and labels)
* ``buildings.geojson``   building footprints for the 3D map (ways and
                          multipolygon relations). Heights come from
                          ``height`` / ``building:levels`` or the tallest
                          tagged ``building:part`` inside; otherwise they are
                          ESTIMATED and flagged ``est = true``: from the median
                          levels of tagged buildings of similar size in the
                          same extract when at least 100 are tagged (Madrid),
                          else from footprint area and building type (Greater
                          Noida has few ``building:levels`` tags).
"""
from __future__ import annotations

import json
import logging
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

LEVEL_HEIGHT_M = 3.2
AREA_BINS_M2 = (150.0, 600.0, 2500.0)        # footprint-size classes for height estimates
MIN_TAGGED = 100                             # tagged buildings needed before the local median is used
LOCAL_TYPES = ("yes", "apartments", "residential")   # block types that follow the local median


def _kind(tags: dict[str, str], mall_words: tuple[str, ...] = ("mall", "plaza")) -> str | None:
    if "highway" in tags or "junction" in tags:
        return None                      # road names such as "India Expo Mart Road"
    name = tags.get("name", "")
    low = name.lower()
    a = tags.get("amenity", "")
    if "expo" in low and ("mart" in low or "centre" in low or "center" in low):
        return "expo"
    if a == "hospital":
        return "hospital"
    if a == "school":
        return "school"
    if a in ("college", "university"):
        return "college"
    if tags.get("shop") == "mall" or a == "marketplace" or re.search(
            r"\b(" + "|".join(map(re.escape, mall_words)) + r")\b", low):
        return "mall"
    if tags.get("railway") == "station" or tags.get("station") == "subway" or (
            tags.get("public_transport") == "station" and tags.get("railway") != "halt"):
        return "metro"
    return None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:48]


def _read(raw_osm: Path):
    root = ET.parse(raw_osm).getroot()
    nodes: dict[str, tuple[float, float]] = {}
    for n in root.iter("node"):
        nodes[n.get("id")] = (float(n.get("lon")), float(n.get("lat")))
    return root, nodes


def _tags(el) -> dict[str, str]:
    return {t.get("k"): t.get("v") for t in el.findall("tag")}


def _way_points(root, nodes) -> dict[str, list[tuple[float, float]]]:
    return {w.get("id"): [nodes[nd.get("ref")] for nd in w.findall("nd") if nd.get("ref") in nodes]
            for w in root.iter("way")}


def _rings(pieces: list[list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    """Join the outer ways of a multipolygon into closed rings; pieces that never close are dropped."""
    todo, rings = [p[:] for p in pieces if len(p) >= 2], []
    while todo:
        ring, joined = todo.pop(0), True
        while ring[0] != ring[-1] and joined:
            joined = False
            for i, p in enumerate(todo):
                if p[0] == ring[-1]:
                    ring = ring + p[1:]
                elif p[-1] == ring[-1]:
                    ring = ring + p[::-1][1:]
                elif p[-1] == ring[0]:
                    ring = p[:-1] + ring
                elif p[0] == ring[0]:
                    ring = p[::-1][:-1] + ring
                else:
                    continue
                todo.pop(i)
                joined = True
                break
        if ring[0] == ring[-1] and len(ring) >= 4:
            rings.append(ring)
    return rings


def _contains(poly: list[tuple[float, float]], x: float, y: float) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _centroid(pts: list[tuple[float, float]]) -> tuple[float, float]:
    return float(np.mean([p[0] for p in pts])), float(np.mean([p[1] for p in pts]))


def _inside(lon, lat, bbox) -> bool:
    return bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]


def extract_pois(raw_osm: Path, bbox, net=None, max_edge_dist: float = 700.0,
                 mall_words: tuple[str, ...] = ("mall", "plaza")) -> list[dict]:
    """Named POIs inside ``bbox``; duplicates (same name and kind) are merged."""
    root, nodes = _read(raw_osm)
    ways = _way_points(root, nodes)
    found: dict[tuple[str, str], list[tuple[float, float]]] = {}
    for el in root:
        if el.tag not in ("node", "way", "relation"):
            continue
        tags = _tags(el)
        name = tags.get("name")
        kind = _kind(tags, mall_words) if name else None
        if not kind:
            continue
        if el.tag == "node":
            pts = [(float(el.get("lon")), float(el.get("lat")))]
        elif el.tag == "way":
            pts = ways.get(el.get("id"), [])
        else:
            pts = [p for m in el.findall("member") if m.get("type") == "way" and m.get("role") in ("outer", "")
                   for p in ways.get(m.get("ref"), [])]
        if not pts:
            continue
        lon, lat = float(np.mean([p[0] for p in pts])), float(np.mean([p[1] for p in pts]))
        if _inside(lon, lat, bbox):
            found.setdefault((kind, name.strip()), []).append((lon, lat))
    pois = []
    for (kind, name), pts in sorted(found.items()):
        lon, lat = float(np.mean([p[0] for p in pts])), float(np.mean([p[1] for p in pts]))
        poi = {"id": f"{kind}_{_slug(name)}", "name": name, "kind": kind, "lon": round(lon, 6),
               "lat": round(lat, 6), "edges": []}
        if net is not None:
            poi["edges"] = nearest_edges(net, lon, lat, max_edge_dist)
        pois.append(poi)
    if net is not None:
        pois = [p for p in pois if p["edges"]]
    return pois


def nearest_edges(net, lon: float, lat: float, radius: float = 700.0, k: int = 4) -> list[str]:
    """Up to ``k`` nearest ordinary edges open to cars (both directions where available)."""
    x, y = net.convertLonLat2XY(lon, lat)
    cands = []
    for e, d in net.getNeighboringEdges(x, y, radius):
        if e.getFunction() == "" and e.allows("passenger") and e.getLength() >= 10:
            cands.append((d, e.getID()))
    cands.sort()
    out: list[str] = []
    for _, eid in cands:
        if eid not in out:
            out.append(eid)
        if len(out) >= k:
            break
    return out


def _area_m2(pts: list[tuple[float, float]]) -> float:
    if len(pts) < 3:
        return 0.0
    lat0 = math.radians(pts[0][1])
    xs = np.array([p[0] for p in pts]) * 111320.0 * math.cos(lat0)
    ys = np.array([p[1] for p in pts]) * 110540.0
    return float(abs(np.dot(xs, np.roll(ys, 1)) - np.dot(ys, np.roll(xs, 1))) / 2)


def _levels(tags: dict[str, str]) -> float | None:
    m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)", tags.get("building:levels", ""))
    return float(m.group(1)) if m else None


def _tagged_height(tags: dict[str, str]) -> float | None:
    for key in ("height", "building:height"):
        m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)", tags.get(key, ""))
        if m:
            return float(m.group(1))
    lv = _levels(tags)
    return lv * LEVEL_HEIGHT_M if lv is not None else None


def _area_bin(area: float) -> int:
    return sum(area >= b for b in AREA_BINS_M2)


def local_levels(samples: list[tuple[float, float]]) -> list[float | None] | None:
    """Median ``building:levels`` per footprint-size class from (area, levels) of tagged buildings.

    None when fewer than ``MIN_TAGGED`` buildings are tagged; a class with fewer than 10 samples is None.
    """
    if len(samples) < MIN_TAGGED:
        return None
    out: list[float | None] = []
    for k in range(len(AREA_BINS_M2) + 1):
        lv = [lev for a, lev in samples if _area_bin(a) == k]
        out.append(float(np.median(lv)) if len(lv) >= 10 else None)
    return out


def estimated_height(tags: dict[str, str], area: float,
                     local: list[float | None] | None = None) -> tuple[float, bool]:
    """Height (m) from OSM tags, else an ESTIMATE from the local median (``local_levels``) or type and area."""
    h = _tagged_height(tags)
    if h is not None:
        return h, False
    btype = tags.get("building", "yes")
    if local and btype in LOCAL_TYPES and local[_area_bin(area)] is not None:
        return local[_area_bin(area)] * LEVEL_HEIGHT_M, True
    if btype in ("apartments", "residential") and area > 400:
        return 30.0, True
    if btype in ("hospital", "university", "college", "commercial", "office", "retail"):
        return 16.0 if area > 1500 else 10.0, True
    if area < 150:
        return 6.0, True
    if area < 600:
        return 9.0, True
    if area < 2500:
        return 12.0, True
    return 15.0, True


def extract_buildings(raw_osm: Path, bbox) -> dict:
    """GeoJSON FeatureCollection of building footprints whose centroid is inside ``bbox``."""
    root, nodes = _read(raw_osm)
    ways = _way_points(root, nodes)
    shapes: list[tuple[dict[str, str], list[tuple[float, float]]]] = []
    parts: list[tuple[tuple[float, float], float]] = []      # centroid and height of tagged building:parts
    for w in root.iter("way"):
        tags, pts = _tags(w), ways[w.get("id")]
        if len(pts) < 4:
            continue
        if "building" in tags:
            shapes.append((tags, pts))
        elif "building:part" in tags and _tagged_height(tags) is not None:
            parts.append((_centroid(pts), _tagged_height(tags)))
    building_ways = {w.get("id") for w in root.iter("way") if "building" in _tags(w)}
    for rel in root.iter("relation"):
        tags = _tags(rel)
        if "building" not in tags:
            continue
        outer = [ways.get(m.get("ref"), []) for m in rel.findall("member")
                 if m.get("type") == "way" and m.get("role") in ("outer", "") and m.get("ref") not in building_ways]
        shapes += [(tags, ring) for ring in _rings(outer)]
    kept = [(tags, pts, _area_m2(pts)) for tags, pts in shapes if _inside(*_centroid(pts), bbox)]
    local = local_levels([(a, _levels(t)) for t, _, a in kept
                          if _levels(t) is not None and t.get("building", "yes") in LOCAL_TYPES])
    feats = []
    for tags, pts, area in kept:
        h, est = estimated_height(tags, area, local)
        inner = [ph for (px, py), ph in parts if _contains(pts, px, py)]
        if _tagged_height(tags) is None and inner:
            h, est = max(inner), False
        feats.append({"type": "Feature",
                      "properties": {"h": round(h, 1), "est": est, "kind": tags.get("building", "yes"),
                                     "name": tags.get("name", "")},
                      "geometry": {"type": "Polygon",
                                   "coordinates": [[[round(a, 6), round(b, 6)] for a, b in pts]]}})
    return {"type": "FeatureCollection", "features": feats,
            "attribution": "(c) OpenStreetMap contributors, ODbL 1.0; heights estimated where est=true",
            "height_estimate": ("median building:levels of tagged buildings of similar size in this extract"
                                if local else "footprint area and building type")}


def build_places(cfg, network_id: str | None = None) -> dict:
    """Write ``pois.json`` and ``buildings.geojson`` into the network folder."""
    import sumolib

    from src.data.network import NET_FILE

    nid = network_id or cfg.study_area.id
    raw = cfg.study_area.places_osm or cfg.study_area.raw_osm
    if not raw.exists():
        hint = "build-places --download" if cfg.study_area.places_osm else "build-network --download"
        raise FileNotFoundError(f"OSM extract not found: {raw} (python cli.py {hint})")
    net = sumolib.net.readNet(str(cfg.network_dir(nid) / NET_FILE), withInternal=False)
    pois = extract_pois(raw, cfg.study_area.bbox, net, mall_words=cfg.study_area.mall_words)
    bld = extract_buildings(raw, cfg.study_area.bbox)
    out = cfg.network_dir(nid)
    (out / "pois.json").write_text(json.dumps({"pois": pois, "source": "OpenStreetMap (ODbL 1.0)"}, indent=1),
                                   encoding="utf-8")
    (out / "buildings.geojson").write_text(json.dumps(bld, separators=(",", ":")), encoding="utf-8")
    est = sum(f["properties"]["est"] for f in bld["features"])
    log.info("wrote %d POIs and %d buildings (%d with estimated height)", len(pois), len(bld["features"]), est)
    return {"pois": len(pois), "buildings": len(bld["features"]), "estimated_heights": int(est),
            "by_kind": {k: sum(p["kind"] == k for p in pois) for k in sorted({p["kind"] for p in pois})}}


def load_pois(cfg, network_id: str | None = None) -> list[dict]:
    p = cfg.network_dir(network_id or cfg.study_area.id) / "pois.json"
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))["pois"]


def resolve_poi_edges(pois: list[dict], ref: str) -> list[list[str]]:
    """Edge lists of the POI ``ref`` (an id) or of every POI of ``category:<kind>[,<kind>...]``."""
    if ref.startswith("category:"):
        kinds = set(ref.split(":", 1)[1].split(","))
        groups = [p["edges"] for p in pois if p["kind"] in kinds and p["edges"]]
    else:
        groups = [p["edges"] for p in pois if p["id"] == ref and p["edges"]]
    if not groups:
        raise ValueError(f"no point of interest matches '{ref}'")
    return groups
