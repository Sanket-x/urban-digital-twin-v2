"""Exclusive approach phases for an isolated signal-association experiment."""
from __future__ import annotations


def exclusive_merge_phases(links: dict[str, list[int]], greens: dict[str, int]) -> dict:
    """Never give different merging approaches green simultaneously."""
    owners = {}
    for approach, indices in links.items():
        if not indices:
            raise ValueError("Every approach needs a controlled link")
        for index in indices:
            if index < 0 or index in owners:
                raise ValueError("Controlled link indices must have one approach owner")
            owners[index] = approach
    if not owners or set(owners) != set(range(max(owners) + 1)):
        raise ValueError("Controlled links must cover a contiguous signal-state vector")
    if set(links) != set(greens) or any(g < 5 for g in greens.values()):
        raise ValueError("Every approach needs a green duration of at least five seconds")
    states, durations = [], []
    for approach in sorted(links):
        green, amber = ["r"] * len(owners), ["r"] * len(owners)
        for index in links[approach]:
            green[index], amber[index] = "G", "y"
        states.extend(["".join(green), "".join(amber), "r" * len(owners)])
        durations.extend([greens[approach], 3, 1])
    return {"states": states, "durations": durations, "offset": 0}
