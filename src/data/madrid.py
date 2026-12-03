"""Madrid open traffic data: detector locations, detector-to-road matching and 15-minute counts.

Source: Ayuntamiento de Madrid, Portal de datos abiertos (CC BY 4.0)
- "Tráfico. Ubicación de los puntos de medida del tráfico" (monthly CSV, latin-1, ';')
- "Tráfico. Histórico de datos del tráfico desde 2013" (monthly ZIP with one CSV)

Historic CSV fields: id, fecha (local time), tipo_elem, intensidad (veh/h over the 15-minute period;
divide by 4 for the count), ocupacion (%), carga (0-100), vmed (km/h, M-30 only), error (N = no error,
E = degraded, S = sample rejected), periodo_integracion (samples received). Negative values mean
missing data.

Detector names usually contain the street, a direction code (N-S, S-N, E-O, O-E; "O" = oeste/west)
and the cross streets, e.g. "Principe Vergara N-S - Concha Espina-Pl. Cataluña". The direction code
is used to pick the correct one of the two opposite SUMO edges of a two-way street.
"""
from __future__ import annotations

import math
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

# heading in degrees (0 = north, clockwise) for each direction code
DIRECTION_HEADING = {"S-N": 0.0, "N-S": 180.0, "O-E": 90.0, "E-O": 270.0}
_DIR_RE = re.compile(r"\b(N-S|S-N|E-O|O-E)\b")
MAX_DIST_M = 20.0          # detector must lie within this distance of the matched edge
HEADING_TOL = 60.0         # direction code must agree with the edge bearing within this angle


def load_locations(path: Path, bbox: tuple[float, float, float, float] | None = None) -> pd.DataFrame:
    loc = pd.read_csv(path, sep=";", encoding="latin-1")
    if bbox is not None:
        lon0, lat0, lon1, lat1 = bbox
        loc = loc[(loc.longitud >= lon0) & (loc.longitud <= lon1) & (loc.latitud >= lat0) & (loc.latitud <= lat1)]
    return loc.reset_index(drop=True)


def direction_code(name: str) -> str | None:
    m = _DIR_RE.search(str(name))
    return m.group(1) if m else None


def _angle_diff(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def _closest_on_shape(shape: list[tuple[float, float]], x: float, y: float) -> tuple[float, float, float]:
    """Distance to a polyline, bearing of the closest segment (deg, 0 = north) and side (+1 left, -1 right)."""
    best = (math.inf, 0.0, 0.0)
    for (ax, ay), (bx, by) in zip(shape, shape[1:]):
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        if L2 <= 0:
            continue
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L2))
        px, py = ax + t * dx, ay + t * dy
        d = math.hypot(x - px, y - py)
        if d < best[0]:
            bearing = math.degrees(math.atan2(dx, dy)) % 360.0
            side = 1.0 if (dx * (y - ay) - dy * (x - ax)) > 0 else -1.0
            best = (d, bearing, side)
    return best


def match_detectors(net, loc: pd.DataFrame, max_dist: float = MAX_DIST_M) -> pd.DataFrame:
    """Match each detector to one SUMO edge.

    Method, in order: (1) if the name has a direction code, the nearest edge whose bearing agrees with
    it; (2) otherwise the nearest edge, preferring an edge that has the detector on its right-hand side
    (right-hand traffic) when two opposite edges are about equally close. Detectors with no passenger
    edge within ``max_dist`` are left unmatched.
    """
    rows = []
    for _, r in loc.iterrows():
        x, y = net.convertLonLat2XY(float(r.longitud), float(r.latitud))
        cands = []
        for edge, _d in net.getNeighboringEdges(x, y, r=max_dist + 15.0):
            if edge.getFunction() == "internal" or not edge.allows("passenger"):
                continue
            d, bearing, side = _closest_on_shape(edge.getShape(), x, y)
            if d <= max_dist:
                cands.append((edge, d, bearing, side))
        code = direction_code(r.nombre)
        method, chosen = "unmatched", None
        if cands and code:
            ok = [c for c in cands if _angle_diff(c[2], DIRECTION_HEADING[code]) <= HEADING_TOL]
            if ok:
                chosen, method = min(ok, key=lambda c: c[1]), "direction_code"
        if chosen is None and cands:
            cands.sort(key=lambda c: c[1])
            chosen, method = cands[0], "nearest"
            if len(cands) > 1 and abs(cands[1][1] - cands[0][1]) < 2.0 and cands[0][3] > 0 > cands[1][3]:
                chosen, method = cands[1], "nearest_right_side"
        rows.append({
            "id": int(r.id), "tipo_elem": r.tipo_elem, "nombre": r.nombre, "lon": float(r.longitud),
            "lat": float(r.latitud), "direction": code, "method": method,
            "edge": chosen[0].getID() if chosen else None,
            "edge_type": chosen[0].getType() if chosen else None,
            "dist_m": round(chosen[1], 2) if chosen else None,
            "edge_bearing": round(chosen[2], 1) if chosen else None,
            "candidates": len(cands),
        })
    return pd.DataFrame(rows)


def read_month(zip_path: Path, ids: set[int], chunksize: int = 2_000_000) -> pd.DataFrame:
    """15-minute records of the given detectors from one monthly ZIP."""
    z = zipfile.ZipFile(zip_path)
    name = z.infolist()[0].filename
    parts = []
    for chunk in pd.read_csv(z.open(name), sep=";", chunksize=chunksize,
                             usecols=["id", "fecha", "intensidad", "ocupacion", "carga", "vmed", "error",
                                      "periodo_integracion"]):
        chunk = chunk[chunk["id"].isin(ids)]
        if len(chunk):
            parts.append(chunk)
    df = pd.concat(parts, ignore_index=True)
    df["fecha"] = pd.to_datetime(df["fecha"])
    for c in ("intensidad", "ocupacion", "carga", "vmed", "periodo_integracion"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["count"] = np.where(df["intensidad"] >= 0, df["intensidad"] / 4.0, np.nan)   # vehicles in 15 min
    df["valid"] = (df["intensidad"] >= 0) & (df["error"] == "N")
    return df


def build_counts(zip_paths: list[Path], ids: set[int]) -> pd.DataFrame:
    frames = [read_month(p, ids) for p in sorted(zip_paths)]
    df = pd.concat(frames, ignore_index=True).sort_values(["id", "fecha"]).drop_duplicates(["id", "fecha"])
    return df.reset_index(drop=True)
