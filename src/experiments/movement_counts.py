"""Route incidence for a counter observing a particular contiguous road movement."""
from __future__ import annotations

from collections import Counter

import numpy as np
from scipy.sparse import csr_matrix


def route_measurements(paths: list[str], measurements: list[tuple[str, ...]]) -> csr_matrix:
    """Count exact contiguous occurrences, including repeated passages, without inventing turns."""
    if any(not m for m in measurements):
        raise ValueError("A measurement needs at least its source road")
    by_length: dict[int, dict[tuple[str, ...], list[int]]] = {}
    for i, movement in enumerate(measurements):
        by_length.setdefault(len(movement), {}).setdefault(movement, []).append(i)
    rr, cc, values = [], [], []
    for j, path in enumerate(paths):
        tokens = path.split()
        for length, index in by_length.items():
            passages = Counter(tuple(tokens[k:k + length]) for k in range(len(tokens) - length + 1))
            for movement, count in passages.items():
                for i in index.get(movement, []):
                    rr.append(i)
                    cc.append(j)
                    values.append(count)
    return csr_matrix((np.asarray(values, float), (rr, cc)), shape=(len(measurements), len(paths)))
