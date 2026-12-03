"""Group route demand while preserving prior route shares inside each OD group."""
from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix


def route_group_expansion(prior: np.ndarray, keys: list[tuple]) -> tuple[csr_matrix, np.ndarray]:
    """Return route <- group proportions and the group's total prior vehicle mass.

    Keys are derived exclusively from route endpoints/geometry. There are no count labels here.
    Each column sums to one, so expanding group demand preserves total vehicle demand.
    """
    q = np.asarray(prior, float)
    if len(q) != len(keys) or not len(q) or not np.isfinite(q).all() or (q <= 0).any():
        raise ValueError("Need matched route keys and finite, strictly positive prior weights")
    groups: dict[tuple, int] = {}
    assignment = np.array([groups.setdefault(key, len(groups)) for key in keys], dtype=int)
    total = np.bincount(assignment, weights=q, minlength=len(groups))
    expansion = csr_matrix((q / total[assignment], (np.arange(len(q)), assignment)),
                           shape=(len(q), len(total)))
    return expansion, total


def endpoint_group_keys(paths: list[str], net, mode: str) -> list[tuple]:
    """Directed exact endpoints or fixed spatial cells; never merge opposite boundary directions."""
    if mode not in {"independent", "exact_od", "zone_250", "zone_500"}:
        raise ValueError("Unknown route grouping mode")
    if mode == "independent":
        return [(i,) for i in range(len(paths))]
    keys = []
    for path in paths:
        tokens = path.split()
        if mode == "exact_od":
            keys.append((tokens[0], tokens[-1]))
            continue
        width = int(mode.split("_")[1])
        endpoints = []
        for eid, origin in ((tokens[0], True), (tokens[-1], False)):
            edge = net.getEdge(eid)
            shape = np.asarray(edge.getShape(), float)
            xy = shape.mean(axis=0)
            direction = shape[-1] - shape[0]
            # Boundary portals keep their exact direction and edge identity.
            fringe = edge.is_fringe(edge.getIncoming() if origin else edge.getOutgoing())
            if fringe:
                endpoints.append(("boundary", eid))
            else:
                sector = int(np.floor((np.arctan2(direction[1], direction[0]) + np.pi) / (np.pi / 2))) % 4
                endpoints.append(("cell", *np.floor(xy / width).astype(int).tolist(), sector))
        keys.append(tuple(endpoints))
    return keys
