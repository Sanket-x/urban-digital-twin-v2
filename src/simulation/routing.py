"""Edge-graph routing used by the incident-response strategies.

Routing is done in Python on the edge-adjacency graph (nodes = SUMO edges,
arcs = lane connections) so the logic is transparent, testable and
independent of SUMO's internal weight storage.

* Arc weight (u -> v) = current cost estimate (travel time, s) of edge v.
* Closed edges get no incoming arcs, so no route can enter them.
* Shortest paths are found with one *reverse* Dijkstra per destination
  (scipy.sparse.csgraph, C implementation): this yields the cost-to-go and the
  next hop for every edge at once, which makes re-routing hundreds of vehicles
  per decision step cheap.
"""
from __future__ import annotations

import networkx as nx
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra


class EdgeRouter:
    def __init__(self, graph: nx.DiGraph):
        self.g = graph
        self.ids: list[str] = list(graph.nodes)
        self.index = {e: i for i, e in enumerate(self.ids)}
        self.free_flow = np.array([graph.nodes[e]["travel_time"] for e in self.ids], dtype=float)
        self.costs = self.free_flow.copy()
        self._src = np.array([self.index[u] for u, _ in graph.edges], dtype=np.int64)
        self._dst = np.array([self.index[v] for _, v in graph.edges], dtype=np.int64)
        self.closed: set[str] = set()
        self._cache: dict[tuple[bool, int], tuple[np.ndarray, np.ndarray]] = {}
        self._version = 0

    # ------------------------------------------------------------ costs
    def _touch(self) -> None:
        self._version += 1
        self._cache.clear()

    def set_closed(self, edges) -> None:
        self.closed = {e for e in edges if e in self.index}
        self._touch()

    def reset_costs(self) -> None:
        self.costs = self.free_flow.copy()
        self._touch()

    def update_costs(self, measured: dict[str, float], alpha: float = 0.3) -> None:
        """Exponentially smooth measured travel times into the cost estimate.

        Edges without a measurement relax towards free-flow time.
        """
        target = self.free_flow.copy()
        for e, tt in measured.items():
            i = self.index.get(e)
            if i is not None and np.isfinite(tt):
                target[i] = max(tt, self.free_flow[i])
        self.costs = (1 - alpha) * self.costs + alpha * target
        self._touch()

    def set_costs(self, costs: dict[str, float]) -> None:
        for e, tt in costs.items():
            i = self.index.get(e)
            if i is not None and np.isfinite(tt):
                self.costs[i] = max(tt, self.free_flow[i])
        self._touch()

    # ---------------------------------------------------------- queries
    def _reverse_matrix(self, use_free_flow: bool) -> csr_matrix:
        table = self.free_flow if use_free_flow else self.costs
        keep = np.ones(len(self._dst), dtype=bool)
        if self.closed:
            closed_idx = np.array([self.index[c] for c in self.closed])
            keep = ~np.isin(self._dst, closed_idx)
        n = len(self.ids)
        # reversed arcs: v -> u with weight cost[v]
        return csr_matrix((table[self._dst[keep]], (self._dst[keep], self._src[keep])), shape=(n, n))

    def _to_destination(self, dst: str, use_free_flow: bool) -> tuple[np.ndarray, np.ndarray]:
        key = (use_free_flow, self.index[dst])
        if key not in self._cache:
            dist, pred = dijkstra(self._reverse_matrix(use_free_flow), directed=True,
                                  indices=self.index[dst], return_predecessors=True)
            self._cache[key] = (dist, pred)
        return self._cache[key]

    def shortest_path(self, src: str, dst: str, use_free_flow: bool = True) -> list[str] | None:
        if src not in self.index or dst not in self.index or dst in self.closed:
            return None
        if src == dst:
            return [src]
        dist, pred = self._to_destination(dst, use_free_flow)
        i = self.index[src]
        if not np.isfinite(dist[i]):
            return None
        path = [i]
        target = self.index[dst]
        while path[-1] != target:
            nxt = pred[path[-1]]
            if nxt < 0 or len(path) > len(self.ids):
                return None
            path.append(int(nxt))
        return [self.ids[k] for k in path]

    def path_cost(self, path: list[str], use_free_flow: bool = False) -> float:
        table = self.free_flow if use_free_flow else self.costs
        total = 0.0
        for e in path[1:]:
            i = self.index.get(e)
            if i is None or e in self.closed:
                return float("inf")
            total += table[i]
        return total

    def alternatives(self, src: str, dst: str, k: int = 3) -> list[list[str]]:
        """Up to ``k`` loop-free alternative paths on free-flow times (for display)."""
        if src not in self.index or dst not in self.index:
            return []
        h = self.g.copy()
        h.remove_nodes_from([c for c in self.closed if c not in (src, dst)])
        for u, v in h.edges:
            h[u][v]["w"] = float(self.free_flow[self.index[v]])
        out: list[list[str]] = []
        try:
            for p in nx.shortest_simple_paths(h, src, dst, weight="w"):
                out.append(p)
                if len(out) >= k:
                    break
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            pass
        return out
