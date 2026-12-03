"""Feature engineering for short-term edge congestion forecasting.

Prediction task
---------------
For every *occupied* edge e (mean vehicles > 0 in the current interval) at
interval t, predict its mean relative speed (vehicle-weighted mean speed /
speed limit) over the NEXT 5 one-minute intervals (t+1 ... t+5). If no
vehicle uses the edge in that window it is in free flow (relative speed 1.0).

Design note: a first version predicted the single 1-minute interval at t+5.
That target is dominated by noise (one or two vehicles, signal cycles): on
the validation runs even persistence had R^2 < 0 and the learned model only
tied the historical average on MAE. The 5-minute window is also the quantity
a router needs (expected travel time over the coming minutes). Results of
both versions are reported (reports/tables/E1_ml_metrics_v1_*.csv).

The same function (:func:`feature_matrix`) is used offline (all intervals of
finished runs, for training/evaluation) and online (latest interval inside a
running simulation, for predictive rerouting), avoiding train/serve skew.

All features are things a traffic operator could observe at time t (edge
speeds/occupancy from detectors or probe vehicles, known closures, the
clock); no future information is used.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import networkx as nx
import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix, diags

HORIZON = 5          # intervals ahead (5 x 60 s = 5 min)
N_LAGS = 3           # past intervals used as lag features
MAX_HOPS = 6         # cap for "distance to nearest closure"

FEATURES = [
    "rel_speed", "rel_speed_l1", "rel_speed_l2", "rel_speed_l3", "rel_speed_trend", "rel_speed_roll5",
    "density", "density_l1", "density_l2", "density_roll5", "halt_frac", "mean_halt", "max_halt",
    "up_density", "up_halt_frac", "down_density", "down_min_rel_speed", "down_halt_frac",
    "net_vehicles", "net_vehicles_trend", "net_rel_speed",
    "closure_hops", "any_closure",
    "length", "lanes", "speed_limit", "priority", "n_in", "n_out", "to_tls", "to_roundabout",
    "betweenness", "time_h",
]


@dataclass
class StaticNetwork:
    edges: list[str]
    table: pd.DataFrame                  # static per-edge attributes (index = edge id)
    up: csr_matrix                       # row-normalised predecessor matrix (E x E)
    down: csr_matrix                     # row-normalised successor matrix (E x E)
    down_bin: csr_matrix                 # successor adjacency (0/1)
    undirected: nx.Graph

    @property
    def index(self) -> dict[str, int]:
        return {e: i for i, e in enumerate(self.edges)}


def static_network(net) -> StaticNetwork:
    from src.data.network import network_graph

    g = network_graph(net)
    edges = sorted(g.nodes)
    idx = {e: i for i, e in enumerate(edges)}
    roundabout = {e for r in net.getRoundabouts() for e in r.getEdges()}
    bc = nx.betweenness_centrality(g, weight="weight", k=min(200, len(edges)), seed=0)
    rows = []
    for e in edges:
        E = net.getEdge(e)
        rows.append({"edge": e, "length": E.getLength(), "lanes": E.getLaneNumber(),
                     "speed_limit": E.getSpeed(), "priority": E.getPriority(),
                     "n_in": g.in_degree(e), "n_out": g.out_degree(e),
                     "to_tls": float(E.getToNode().getType() == "traffic_light"),
                     "to_roundabout": float(e in roundabout or any(o.getID() in roundabout for o in E.getOutgoing())),
                     "betweenness": bc.get(e, 0.0), "type": E.getType()})
    table = pd.DataFrame(rows).set_index("edge")
    n = len(edges)
    src = [idx[u] for u, v in g.edges]
    dst = [idx[v] for u, v in g.edges]
    down_bin = csr_matrix((np.ones(len(src)), (src, dst)), shape=(n, n))
    up_bin = down_bin.T.tocsr()

    def norm(m):
        deg = np.asarray(m.sum(axis=1)).ravel()
        return diags(np.where(deg > 0, 1.0 / np.maximum(deg, 1), 0.0)) @ m

    return StaticNetwork(edges, table, norm(up_bin).tocsr(), norm(down_bin).tocsr(), down_bin, g.to_undirected())


def pivot_states(edge_states: pd.DataFrame, static: StaticNetwork) -> dict[str, np.ndarray]:
    """Turn long-format edge states into T x E arrays aligned with ``static.edges``."""
    es = edge_states[edge_states["edge"].isin(static.table.index)]
    times = np.sort(es["t"].unique())

    def piv(col, fill):
        return (es.pivot_table(index="t", columns="edge", values=col, aggfunc="first")
                  .reindex(index=times, columns=static.edges).to_numpy(dtype=float, na_value=fill))

    veh = np.nan_to_num(piv("mean_veh", 0.0))
    speed = piv("mean_speed", np.nan)
    limit = static.table["speed_limit"].to_numpy()
    rel = np.where(veh > 0, np.clip(np.nan_to_num(speed, nan=0.0) / limit, 0, 1.5), 1.0)
    return {"t": times, "veh": veh, "halt": np.nan_to_num(piv("mean_halt", 0.0)),
            "max_halt": np.nan_to_num(piv("max_halt", 0.0)), "rel": rel,
            "closed": np.nan_to_num(piv("closed", 0.0)).astype(bool)}


def closure_hops(static: StaticNetwork, closed_idx: np.ndarray) -> np.ndarray:
    """Hop distance (undirected) from every edge to the nearest closed edge, capped."""
    out = np.full(len(static.edges), float(MAX_HOPS))
    if len(closed_idx) == 0:
        return out
    seen = {static.edges[i]: 0 for i in closed_idx}
    q = deque(seen.items())
    while q:
        e, d = q.popleft()
        if d >= MAX_HOPS:
            continue
        for nb in static.undirected.neighbors(e):
            if nb not in seen:
                seen[nb] = d + 1
                q.append((nb, d + 1))
    idx = static.index
    for e, d in seen.items():
        out[idx[e]] = d
    return out


def feature_matrix(A: dict[str, np.ndarray], static: StaticNetwork, t_indices: list[int]) -> pd.DataFrame:
    """Features for all edges at the given interval indices (needs N_LAGS of history)."""
    tab = static.table
    lane_km = (tab["length"].to_numpy() * tab["lanes"].to_numpy()) / 1000.0
    density = A["veh"] / lane_km
    rel_w = A["rel"] * A["veh"]
    halt_frac = np.where(A["veh"] > 0, A["halt"] / np.maximum(A["veh"], 1e-9), 0.0)
    frames = []
    hop_cache: dict[bytes, np.ndarray] = {}
    for ti in t_indices:
        def lag(arr, k, ti=ti):
            return arr[max(ti - k, 0)]

        rel = A["rel"][ti]
        closed = A["closed"][ti]
        key = np.packbits(closed).tobytes()
        if key not in hop_cache:
            hop_cache[key] = closure_hops(static, np.nonzero(closed)[0])
        veh_net = A["veh"][ti].sum()
        w = A["veh"][ti]
        f = {
            "rel_speed": rel, "rel_speed_l1": lag(A["rel"], 1), "rel_speed_l2": lag(A["rel"], 2),
            "rel_speed_l3": lag(A["rel"], 3), "rel_speed_trend": rel - lag(A["rel"], 3),
            "rel_speed_roll5": _window_mean(rel_w, A["veh"], max(ti - 4, 0), ti + 1),
            "density": density[ti], "density_l1": lag(density, 1), "density_l2": lag(density, 2),
            "density_roll5": density[max(ti - 4, 0): ti + 1].mean(axis=0),
            "halt_frac": halt_frac[ti], "mean_halt": A["halt"][ti], "max_halt": A["max_halt"][ti],
            "up_density": static.up @ density[ti], "up_halt_frac": static.up @ halt_frac[ti],
            "down_density": static.down @ density[ti], "down_halt_frac": static.down @ halt_frac[ti],
            "down_min_rel_speed": _min_over_neighbours(static.down_bin, rel),
            "net_vehicles": np.full(len(rel), veh_net),
            "net_vehicles_trend": np.full(len(rel), veh_net - A["veh"][max(ti - 5, 0)].sum()),
            "net_rel_speed": np.full(len(rel), float((rel * w).sum() / w.sum()) if w.sum() > 0 else 1.0),
            "closure_hops": hop_cache[key], "any_closure": np.full(len(rel), float(closed.any())),
            "time_h": np.full(len(rel), A["t"][ti] / 3600.0),
            "edge": static.edges, "t": np.full(len(rel), A["t"][ti]),
            "occupied": A["veh"][ti] > 0, "closed_now": closed,
        }
        frames.append(pd.DataFrame(f))
    X = pd.concat(frames, ignore_index=True)
    st = tab[["length", "lanes", "speed_limit", "priority", "n_in", "n_out", "to_tls", "to_roundabout",
              "betweenness"]]
    X = X.join(st, on="edge")
    return X


def _window_mean(rel_w: np.ndarray, veh: np.ndarray, a: int, b: int) -> np.ndarray:
    """Vehicle-weighted mean relative speed over intervals [a, b); 1.0 if no vehicles."""
    num, den = rel_w[a:b].sum(axis=0), veh[a:b].sum(axis=0)
    return np.where(den > 0, num / np.maximum(den, 1e-9), 1.0)


def _min_over_neighbours(adj: csr_matrix, values: np.ndarray) -> np.ndarray:
    out = np.ones(adj.shape[0])
    for i in range(adj.shape[0]):
        nb = adj.indices[adj.indptr[i]:adj.indptr[i + 1]]
        if len(nb):
            out[i] = values[nb].min()
    return out


def supervised_rows(edge_states: pd.DataFrame, static: StaticNetwork, horizon: int = HORIZON,
                    window: int | None = None) -> pd.DataFrame:
    """All (edge, t) rows with features and the target.

    Target: mean rel. speed over the last ``window`` intervals before t+horizon, i.e. over
    t+horizon-window+1 ... t+horizon. ``window=None`` uses the whole horizon (t+1 ... t+horizon),
    the E1 definition.
    """
    A = pivot_states(edge_states, static)
    T = len(A["t"])
    t_idx = list(range(N_LAGS, T - horizon))
    if not t_idx:
        return pd.DataFrame()
    w = horizon if window is None else min(window, horizon)
    X = feature_matrix(A, static, t_idx)
    E = len(static.edges)
    rel_w = A["rel"] * A["veh"]
    X["target"] = np.concatenate([_window_mean(rel_w, A["veh"], ti + 1 + horizon - w, ti + 1 + horizon)
                                  for ti in t_idx])
    X["closed_target"] = np.concatenate([A["closed"][ti + 1: ti + 1 + horizon].any(axis=0) for ti in t_idx])
    X = X[X["occupied"] & ~X["closed_now"] & ~X["closed_target"]].copy()
    assert len(X) <= len(t_idx) * E
    return X.reset_index(drop=True)


def congestion_class(rel_speed: np.ndarray | pd.Series) -> np.ndarray:
    """0 = free (>= 0.7), 1 = moderate (0.4-0.7), 2 = heavy (< 0.4) relative speed."""
    r = np.asarray(rel_speed, dtype=float)
    return np.where(r >= 0.7, 0, np.where(r >= 0.4, 1, 2))
