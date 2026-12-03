"""Audit and shorten implausible route alternatives while preserving their exact endpoint roads."""
from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra


def legal_fastest_paths(net, paths: list[str]) -> tuple[list[str], list[dict]]:
    """Only existing passenger-road connections enter the graph; no turns are invented."""
    edges = sorted([e for e in net.getEdges() if e.allows("passenger")], key=lambda e: e.getID())
    ei = {e.getID(): i for i, e in enumerate(edges)}
    seconds = np.array([max(e.getLength(), .01) / max(e.getSpeed(), .1) for e in edges])
    rr, cc, weight = [], [], []
    for i, e in enumerate(edges):
        for after in e.getOutgoing():
            if after.getID() in ei:
                rr.append(i)
                cc.append(ei[after.getID()])
                weight.append(seconds[ei[after.getID()]])
    graph = csr_matrix((weight, (rr, cc)), shape=(len(edges), len(edges)))
    origins = sorted({ei[p.split()[0]] for p in paths})
    origin_row = {source: i for i, source in enumerate(origins)}
    distance, predecessor = dijkstra(graph, directed=True, indices=origins, return_predecessors=True)
    repaired, audit = [], []
    for path in paths:
        tokens = path.split()
        idx = [ei[e] for e in tokens]
        source, destination = idx[0], idx[-1]
        if not np.isfinite(distance[origin_row[source], destination]):
            raise ValueError("An original route's exact endpoint roads became unreachable")
        reverse = [destination]
        while reverse[-1] != source:
            parent = int(predecessor[origin_row[source], reverse[-1]])
            if parent < 0 or parent in reverse:
                raise ValueError("Invalid shortest-path predecessor chain")
            reverse.append(parent)
        shortest = [edges[i].getID() for i in reversed(reverse)]
        for a, b in zip(shortest, shortest[1:]):
            if net.getEdge(b) not in net.getEdge(a).getOutgoing():
                raise ValueError("Shortest path invented an unsupported turn")
        if shortest[0] != tokens[0] or shortest[-1] != tokens[-1]:
            raise ValueError("Route endpoints changed")
        nodes = [net.getEdge(tokens[0]).getFromNode().getID()] + [net.getEdge(e).getToNode().getID() for e in tokens]
        original_time = float(seconds[idx].sum())
        fastest_time = float(seconds[source] + distance[origin_row[source], destination])
        repaired.append(" ".join(shortest))
        audit.append({"node_cycle": len(nodes) != len(set(nodes)), "seconds": original_time,
                      "fastest_seconds": fastest_time, "detour_ratio": original_time / max(fastest_time, .01)})
    return repaired, audit
