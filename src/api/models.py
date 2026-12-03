"""Request models shared by the API modules (kept separate to avoid import cycles)."""
from __future__ import annotations

from pydantic import BaseModel

from src.simulation.scenario import Incident, ScenarioError


class DisruptionIn(BaseModel):
    """UI disruption; mapped onto the simulator's incident kinds by :func:`to_incident`."""

    kind: str = "closure"   # closure | lane_closure | accident | waterlogging | slowdown | vip | signal_failure
    edges: list[str] = []
    tls: list[str] = []
    start: int = 600
    end: int | None = 2400
    lanes: int = 1
    speed_kmh: float | None = None


class EventIn(BaseModel):
    poi: str
    start: int
    end: int
    vehicles: int
    direction: str = "to"
    mix: str = "default"


class PolicyIn(BaseModel):
    odd_even: float = 0.0
    bus_shift: float = 0.0
    truck_ban: list[float] | None = None


class EmergencyIn(BaseModel):
    origin: str
    destination: str
    depart: int = 600
    preemption: bool = True


# ASSUMED behaviour of the UI disruption presets (documented in docs/FEATURES_V2.md)
ACCIDENT_PASSING_KMH = 20.0       # drivers slow down when passing an accident
WATERLOGGING_KMH = 10.0           # default crawl speed through a flooded stretch


def to_incident(d: DisruptionIn) -> Incident:
    def kmh(v):
        return None if v is None else float(v) / 3.6

    edges, start, end = tuple(d.edges), int(d.start), (None if d.end is None else int(d.end))
    if d.kind in ("closure", "vip"):
        return Incident(edges, start, end, "closure")
    if d.kind == "lane_closure":
        return Incident(edges, start, end, "lane_closure", lanes=max(1, d.lanes), speed=kmh(d.speed_kmh))
    if d.kind == "accident":
        return Incident(edges, start, end, "lane_closure", lanes=max(1, d.lanes),
                        speed=kmh(d.speed_kmh or ACCIDENT_PASSING_KMH))
    if d.kind == "waterlogging":
        v = kmh(d.speed_kmh or WATERLOGGING_KMH)
        if d.lanes > 0:
            return Incident(edges, start, end, "lane_closure", lanes=d.lanes, speed=v)
        return Incident(edges, start, end, "slowdown", speed=v)
    if d.kind == "slowdown":
        return Incident(edges, start, end, "slowdown", speed=kmh(d.speed_kmh or WATERLOGGING_KMH))
    if d.kind == "signal_failure":
        return Incident((), start, end, "signal_failure", tls=tuple(d.tls))
    raise ScenarioError(f"unknown disruption kind '{d.kind}'")
