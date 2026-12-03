"""Alternative routes around a closure (used by the dashboards and the API)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def _heading(geo_idx: pd.DataFrame, edge: str, at_end: bool) -> float:
    lon, lat = geo_idx.at[edge, "lon"], geo_idx.at[edge, "lat"]
    (x0, y0), (x1, y1) = ((lon[-2], lat[-2]), (lon[-1], lat[-1])) if at_end else ((lon[0], lat[0]), (lon[1], lat[1]))
    return float(np.arctan2(y1 - y0, (x1 - x0) * np.cos(np.radians(y0))))


def _turn(a: float, b: float) -> float:
    return abs((b - a + np.pi) % (2 * np.pi) - np.pi)


def straight_chain(router, geo_idx: pd.DataFrame, edge: str, steps: int, forward: bool, avoid: set) -> list[str]:
    """Follow the straightest successor (or predecessor) for ``steps`` edges."""
    chain, e = [], edge
    for _ in range(steps):
        nbrs = [n for n in (router.g.successors(e) if forward else router.g.predecessors(e)) if n not in avoid]
        if not nbrs:
            break
        if forward:
            e = min(nbrs, key=lambda n: _turn(_heading(geo_idx, e, True), _heading(geo_idx, n, False)))
        else:
            e = min(nbrs, key=lambda n: _turn(_heading(geo_idx, n, True), _heading(geo_idx, e, False)))
        chain.append(e)
    return chain


def detour_routes(router, geo: pd.DataFrame, closed: list[str], k: int = 3) -> list[list[str]]:
    """Alternative routes around a closure for traffic that was going straight through it.

    Origin: the straight-ahead approach edge 1-2 edges before the closure.
    Destination: the straight-ahead continuation 2-4 edges after it. Paths are
    k-shortest free-flow paths that avoid the closed edge(s).
    """
    if not closed or closed[0] not in router.index:
        return []
    c, avoid = closed[0], set(closed)
    geo_idx = geo.set_index("edge")
    ups = straight_chain(router, geo_idx, c, 2, forward=False, avoid=avoid)
    downs = straight_chain(router, geo_idx, c, 4, forward=True, avoid=avoid)
    old = set(router.closed)
    router.set_closed(avoid)
    try:
        for d in downs[1:] + downs[:1]:          # prefer rejoining 2+ edges beyond the closure
            for u in ups[::-1] + ups:            # prefer starting further upstream
                alts = [p for p in router.alternatives(u, d, k) if len(p) >= 3]
                if alts:
                    return alts
    finally:
        router.set_closed(old)
    return []
