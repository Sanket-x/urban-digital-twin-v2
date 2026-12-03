"""Recover survey sampling weights and timestamped counter incidence without local count labels."""
from __future__ import annotations

import numpy as np
import pandas as pd


def survey_point_metadata(survey: pd.DataFrame, zone_ids: set, k: int = 5) -> pd.DataFrame:
    """Match the cached EDM regional routing's original point-index construction."""
    if k < 1:
        raise ValueError("Need a positive number of samples per survey trip")
    dep = (survey.VORIHORAINI // 100) * 3600 + (survey.VORIHORAINI % 100) * 60
    trips = survey[survey.MODO_PRIORITARIO.isin([10, 11, 12, 13, 17, 18, 19]) & dep.between(22500, 33300)].copy()
    trips["departure"] = dep.loc[trips.index]
    trips = trips.reset_index(drop=True)
    valid = np.flatnonzero(trips.VORIZT1259.isin(zone_ids) & trips.VDESZT1259.isin(zone_ids))
    points = pd.DataFrame({"trip": np.repeat(valid, k),
                           "w": np.repeat(trips.iloc[valid].ELE_G_POND_ESC2.to_numpy(float) / k, k),
                           "departure": np.repeat(trips.iloc[valid].departure.to_numpy(float), k)})
    points.index.name = "pt"
    return points


def window_entries(edges: list[str], exit_times: np.ndarray, departure: float, edge_rows: dict[str, int],
                   begin: float = 28800, end: float = 32400) -> list[int]:
    """A traversal is counted at its entry time, including departure on the first road."""
    exit_times = np.asarray(exit_times, float)
    if len(edges) != len(exit_times) or not len(edges):
        raise ValueError("Every route edge needs one exit timestamp")
    times = np.r_[departure, exit_times[:-1]]
    if not np.isfinite(times).all() or (np.diff(times) < 0).any() or end <= begin:
        raise ValueError("Route entry times must be finite and chronological")
    return [edge_rows[e] for e, t in zip(edges, times) if e in edge_rows and begin <= t < end]
