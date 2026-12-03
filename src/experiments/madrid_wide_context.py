"""Missing-counter features using permitted measured road counts and network geometry."""
from __future__ import annotations

import numpy as np


def wide_context(static: np.ndarray, distances: np.ndarray, euclidean: np.ndarray,
                 headings: np.ndarray, lanes: np.ndarray, names: list[str],
                 reference_indices: np.ndarray, reference_counts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Each feature row excludes its own road even when it belongs to the reference set."""
    reference_indices, reference_counts = np.asarray(reference_indices), np.asarray(reference_counts, float)
    if len(reference_indices) != len(reference_counts) or len(reference_indices) < 2:
        raise ValueError("Need at least two matched reference roads")
    if len(set(reference_indices)) != len(reference_indices):
        raise ValueError("Reference roads must be unique")
    features, baseline = [], []
    for i in range(len(static)):
        allowed = reference_indices != i
        ri, counts = reference_indices[allowed], reference_counts[allowed]
        upstream, downstream = distances[ri, i], distances[i, ri]
        either = np.minimum(upstream, downstream)
        same = np.array([bool(names[i]) and names[i] == names[j] for j in ri])
        similarity = headings[ri] @ headings[i]
        street = either.copy()
        street[~same | (similarity < .5)] = np.inf
        per_lane = counts / np.maximum(lanes[ri], 1)
        row, candidates = [], []
        for mode, distance in enumerate((upstream, downstream, either, street, euclidean[i, ri])):
            order = np.argsort(distance)
            chosen = order[np.isfinite(distance[order]) & (distance[order] <= 2000)][:3]
            for k in range(3):
                if k < len(chosen):
                    j = chosen[k]
                    row.extend([np.log1p(counts[j]), np.log1p(per_lane[j]), np.log1p(distance[j]),
                                lanes[ri[j]], similarity[j], float(same[j]), 1.0])
                else:
                    row.extend([0, 0, np.log1p(5000), 0, 0, 0, 0])
            if mode in (2, 3) and len(chosen):
                w = 1 / (distance[chosen] + 100)
                estimate = np.average(per_lane[chosen], weights=w) * lanes[i]
                candidates.append((mode, estimate))
        chosen_estimates = [p for mode, p in candidates if mode == 3]
        if not chosen_estimates:
            chosen_estimates = [p for _, p in candidates]
        b = float(np.mean(chosen_estimates)) if chosen_estimates else float(np.median(per_lane) * lanes[i])
        baseline.append(b)
        features.append(row + [np.log1p(b)])
    return np.column_stack([static, np.asarray(features)]), np.asarray(baseline)
