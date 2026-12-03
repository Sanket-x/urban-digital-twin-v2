"""Scenario definitions and validation.

A :class:`Scenario` fully specifies one simulation run: network, synthetic
demand, random seed, optional incident(s), incident-response strategy and the
traffic-signal plan. Its canonical JSON form is hashed into the run id, so the
same scenario always maps to the same id (and cached results).

Version 2 added (all optional, all off by default):

* a clock and a 24-hour demand curve (``clock_start``, ``day_type``,
  ``demand_profile="diurnal"``),
* mixed Indian traffic (``vehicle_mix``), weather (``weather``),
* more disruption kinds (lane closure, slowdown, signal failure) and several
  simultaneous disruptions (``extra_incidents``),
* demand events around points of interest (``events``), demand policies
  (``policy``) and an emergency vehicle (``emergency``).

Fields at their default value are left out of the hashed specification, so
every scenario defined before version 2 keeps its run id and cached results.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from src.data.demand import MAX_VPH

INCIDENT_KINDS = ("closure", "lane_closure", "slowdown", "signal_failure")
RESPONSES = ("none", "broadcast", "dynamic", "predictive", "split")
PROFILES = ("uniform", "peaked", "diurnal")
DAY_TYPES = ("weekday", "weekend")
VEHICLE_MIXES = ("car_only", "india_mixed")
WEATHERS = ("clear", "light_rain", "heavy_rain", "fog")
EVENT_DIRECTIONS = ("to", "from", "both")
EVENT_MIXES = ("default", "feeder")
MAX_DEMAND_DURATION = 24 * 3600


class ScenarioError(ValueError):
    """Raised for invalid scenario definitions."""


@dataclass(frozen=True)
class Incident:
    """A disruption on one or more edges (or signals) between ``start`` and ``end`` (s).

    * ``closure``        - all lanes closed to private traffic
    * ``lane_closure``   - ``lanes`` lanes closed (counted from the kerb side);
                           optional ``speed`` cap (m/s) on the open lanes, e.g. a work zone
    * ``slowdown``       - speed cap ``speed`` (m/s) on all lanes, e.g. waterlogging
    * ``signal_failure`` - the signals ``tls`` switch off (junction runs unsignalised)
    """

    edges: tuple[str, ...]
    start: int
    end: int | None = None           # None = active until the end of the run
    kind: str = "closure"
    lanes: int = 0
    speed: float | None = None
    tls: tuple[str, ...] = ()

    def active(self, t: float) -> bool:
        return t >= self.start and (self.end is None or t < self.end)


@dataclass(frozen=True)
class Response:
    """How drivers / the traffic manager respond to an incident.

    * ``none``       - drivers learn about the closure only when they reach it
                       (edge directly upstream) and then take the free-flow detour.
    * ``broadcast``  - at closure time every affected vehicle (and every later
                       departure) is rerouted on free-flow travel times.
    * ``dynamic``    - broadcast + a share ``compliance`` of vehicles is re-routed
                       every ``period`` s on measured (smoothed) travel times,
                       switching only if the expected gain is at least ``min_gain``.
    * ``predictive`` - as ``dynamic`` but edge costs come from the ML congestion
                       forecaster instead of the latest measurements.
    * ``split``      - affected vehicles are assigned to the pre-computed detours
                       around the closure in the shares ``split`` (the rest are not
                       informed and detour on arrival).
    """

    name: str = "none"
    compliance: float = 1.0
    period: int = 120
    min_gain: float = 0.1
    split: tuple[float, ...] = ()


@dataclass(frozen=True)
class DemandEvent:
    """Extra trips to/from a point of interest (or every POI of a category).

    ``poi`` is a POI id from ``networks/<id>/pois.json`` or ``category:<kind>``
    (e.g. ``category:school``). Trips depart uniformly in [start, end) seconds.
    """

    poi: str
    start: int
    end: int
    vehicles: int
    direction: str = "to"
    mix: str = "default"


@dataclass(frozen=True)
class Policy:
    """Demand-management policies (applied to the synthetic demand).

    * ``odd_even``  - share of private-car trips removed (plate rationing)
    * ``bus_shift`` - share of private-car trips moved to buses
    * ``truck_ban`` - clock hours [from, to) in which trucks may not enter;
                      their trips are delayed until the ban ends
    """

    odd_even: float = 0.0
    bus_shift: float = 0.0
    truck_ban: tuple[float, float] | None = None


@dataclass(frozen=True)
class Emergency:
    """One emergency vehicle from ``origin`` to ``destination`` edge, departing at ``depart`` s.

    With ``preemption`` the signals on its route switch to green as it approaches.
    """

    origin: str
    destination: str
    depart: int
    preemption: bool = False


_V2_DEFAULTS: dict[str, Any] = {"clock_start": None, "day_type": "weekday", "vehicle_mix": "car_only",
                                "weather": "clear", "extra_incidents": (), "events": (), "policy": None,
                                "emergency": None}
_INCIDENT_V2_DEFAULTS: dict[str, Any] = {"lanes": 0, "speed": None, "tls": ()}
_RESPONSE_V2_DEFAULTS: dict[str, Any] = {"split": ()}


def _strip(d: dict, defaults: dict) -> dict:
    for k, v in defaults.items():
        if k in d and (d[k] == v or (isinstance(v, tuple) and list(d[k]) == list(v))):
            d.pop(k)
    return d


def _incident_spec(d: dict) -> dict:
    d = _strip(dict(d), _INCIDENT_V2_DEFAULTS)
    d["edges"] = sorted(d["edges"])
    if "tls" in d:
        d["tls"] = sorted(d["tls"])
    return d


@dataclass(frozen=True)
class Scenario:
    name: str
    network_id: str
    vehicles_per_hour: int
    seed: int
    demand_profile: str = "uniform"
    demand_level: str | None = None
    demand_duration: int = 3600
    max_duration: int = 5400
    incident: Incident | None = None
    response: Response = field(default_factory=Response)
    signal_plan: str = "default"
    # ---- version 2 (optional) ----
    clock_start: float | None = None          # hour of day at t = 0 (e.g. 7.5 = 07:30)
    day_type: str = "weekday"
    vehicle_mix: str = "car_only"
    weather: str = "clear"
    extra_incidents: tuple[Incident, ...] = ()
    events: tuple[DemandEvent, ...] = ()
    policy: Policy | None = None
    emergency: Emergency | None = None

    # ------------------------------------------------------------------ ids
    def spec(self) -> dict[str, Any]:
        """Canonical, JSON-serialisable description (excludes the free-text name).

        Version-2 fields at their defaults are omitted so pre-v2 run ids are unchanged.
        """
        d = asdict(self)
        d.pop("name")
        if self.incident is None:
            d["incident"] = None
            d["response"] = None          # responses are irrelevant without an incident
        else:
            d["incident"] = _incident_spec(d["incident"])
            d["response"] = _strip(d["response"], _RESPONSE_V2_DEFAULTS)
        d["extra_incidents"] = [_incident_spec(x) for x in d["extra_incidents"]]
        return _strip(d, _V2_DEFAULTS)

    def key(self, extra: str = "") -> str:
        blob = json.dumps(self.spec(), sort_keys=True) + extra
        return hashlib.sha256(blob.encode()).hexdigest()[:12]

    def with_(self, **kw) -> "Scenario":
        return replace(self, **kw)

    @property
    def incidents(self) -> tuple[Incident, ...]:
        """All disruptions: the primary incident (if any) followed by the extra ones."""
        return ((self.incident,) if self.incident is not None else ()) + tuple(self.extra_incidents)

    @property
    def is_v2(self) -> bool:
        return any(k in self.spec() for k in _V2_DEFAULTS)

    def clock_label(self, t: float) -> str:
        """Wall-clock label (HH:MM) of simulation time ``t``; plain minutes without a clock."""
        if self.clock_start is None:
            return f"{t / 60:.0f} min"
        h = (self.clock_start + t / 3600.0) % 24
        return f"{int(h):02d}:{int(round((h % 1) * 60)) % 60:02d}"

    def comparability_key(self) -> tuple:
        """Scenarios with equal keys share network, demand, seed and horizon."""
        return (self.network_id, self.vehicles_per_hour, self.demand_profile, self.seed,
                self.demand_duration, self.max_duration, self.clock_start, self.day_type, self.vehicle_mix,
                tuple(self.events))

    # ----------------------------------------------------------- validation
    def validate(self, edge_ids: set[str] | None = None, tls_ids: set[str] | None = None) -> None:
        errors = []
        if not self.name or len(self.name) > 80:
            errors.append("name must be 1-80 characters")
        if not (1 <= self.vehicles_per_hour <= MAX_VPH):
            errors.append(f"vehicles_per_hour must be within 1..{MAX_VPH}")
        if self.demand_profile not in PROFILES:
            errors.append(f"demand_profile must be one of {PROFILES}")
        if not (0 <= self.seed < 2**31):
            errors.append("seed must be a non-negative 32-bit integer")
        if not (60 <= self.demand_duration <= MAX_DEMAND_DURATION):
            errors.append("demand_duration must be between 60 s and 24 h")
        if not (self.demand_duration <= self.max_duration <= self.demand_duration + 4 * 3600):
            errors.append("max_duration must be >= demand_duration (and at most 4 h longer)")
        if self.clock_start is not None and not (0 <= self.clock_start < 24):
            errors.append("clock_start must be an hour in [0, 24)")
        if self.demand_profile == "diurnal" and self.clock_start is None:
            errors.append("the diurnal demand profile needs a clock_start hour")
        if self.day_type not in DAY_TYPES:
            errors.append(f"day_type must be one of {DAY_TYPES}")
        if self.vehicle_mix not in VEHICLE_MIXES:
            errors.append(f"vehicle_mix must be one of {VEHICLE_MIXES}")
        if self.weather not in WEATHERS:
            errors.append(f"weather must be one of {WEATHERS}")
        for i, inc in enumerate(self.incidents):
            errors += [f"incident {i + 1}: {e}" if i else e for e in self._incident_errors(inc, edge_ids, tls_ids)]
        r = self.response
        if r.name not in RESPONSES:
            errors.append(f"response must be one of {RESPONSES}")
        if not (0.0 <= r.compliance <= 1.0):
            errors.append("response compliance must be in [0, 1]")
        if not (10 <= r.period <= 1800):
            errors.append("response period must be within 10..1800 s")
        if not (0.0 <= r.min_gain < 1.0):
            errors.append("response min_gain must be in [0, 1)")
        if r.name == "split":
            if not (1 <= len(r.split) <= 4) or any(s < 0 for s in r.split) or sum(r.split) > 1.0 + 1e-9:
                errors.append("split response needs 1-4 non-negative shares summing to at most 1")
            if self.incident is None or self.incident.kind != "closure":
                errors.append("the split response needs a full road closure as the primary incident")
        for ev in self.events:
            if not ev.poi:
                errors.append("event needs a POI id or category:<kind>")
            if not (0 <= ev.start < ev.end <= self.max_duration):
                errors.append("event window must lie within the simulation horizon")
            if not (1 <= ev.vehicles <= 20000):
                errors.append("event vehicles must be within 1..20000")
            if ev.direction not in EVENT_DIRECTIONS:
                errors.append(f"event direction must be one of {EVENT_DIRECTIONS}")
            if ev.mix not in EVENT_MIXES:
                errors.append(f"event mix must be one of {EVENT_MIXES}")
        if self.policy is not None:
            p = self.policy
            if not (0 <= p.odd_even <= 0.9 and 0 <= p.bus_shift <= 0.9 and p.odd_even + p.bus_shift <= 0.9):
                errors.append("policy shares must be in [0, 0.9] and together at most 0.9")
            if p.truck_ban is not None:
                a, b = p.truck_ban
                if not (0 <= a < 24 and 0 <= b <= 24 and a != b):
                    errors.append("truck_ban must be two different clock hours")
                if self.clock_start is None:
                    errors.append("truck_ban needs a clock (clock_start)")
        if self.emergency is not None:
            em = self.emergency
            if em.origin == em.destination:
                errors.append("emergency origin and destination must differ")
            if not (0 <= em.depart < self.max_duration):
                errors.append("emergency departure must lie within the simulation horizon")
            if edge_ids is not None:
                bad = [e for e in (em.origin, em.destination) if e not in edge_ids]
                if bad:
                    errors.append(f"unknown emergency edges: {bad}")
        if not self.signal_plan or any(c in self.signal_plan for c in "/\\:") or ".." in self.signal_plan:
            errors.append("signal_plan must be a plain plan name")
        if errors:
            raise ScenarioError("; ".join(errors))

    def _incident_errors(self, inc: Incident, edge_ids, tls_ids) -> list[str]:
        errors = []
        if inc.kind not in INCIDENT_KINDS:
            return [f"incident kind must be one of {INCIDENT_KINDS}"]
        if inc.kind == "signal_failure":
            if not inc.tls:
                errors.append("signal failure must reference at least one traffic light")
            if tls_ids is not None:
                unknown = [t for t in inc.tls if t not in tls_ids]
                if unknown:
                    errors.append(f"unknown traffic lights: {unknown[:5]}")
        elif not inc.edges:
            errors.append("incident must reference at least one edge")
        if inc.kind == "lane_closure" and inc.lanes < 1:
            errors.append("lane closure must close at least one lane")
        if inc.kind == "slowdown" and inc.speed is None:
            errors.append("slowdown needs a speed")
        if inc.speed is not None and not (0.5 <= inc.speed <= 40):
            errors.append("incident speed must be within 0.5..40 m/s")
        if not (0 <= inc.start < self.max_duration):
            errors.append("incident start must lie within the simulation horizon")
        if inc.end is not None and inc.end <= inc.start:
            errors.append("incident end must be after its start")
        if edge_ids is not None:
            unknown = [e for e in inc.edges if e not in edge_ids]
            if unknown:
                errors.append(f"unknown incident edges: {unknown[:5]}")
        return errors

    # -------------------------------------------------------- serialisation
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Scenario":
        d = dict(d)
        d["incident"] = _incident_from(d.get("incident"))
        resp = d.get("response")
        if resp:
            resp = dict(resp)
            resp["split"] = tuple(resp.get("split") or ())
            d["response"] = Response(**resp)
        else:
            d["response"] = Response()
        d["extra_incidents"] = tuple(_incident_from(x) for x in d.get("extra_incidents") or ())
        d["events"] = tuple(DemandEvent(**e) for e in d.get("events") or ())
        pol = d.get("policy")
        if pol:
            pol = dict(pol)
            pol["truck_ban"] = tuple(pol["truck_ban"]) if pol.get("truck_ban") else None
            d["policy"] = Policy(**pol)
        else:
            d["policy"] = None
        d["emergency"] = Emergency(**d["emergency"]) if d.get("emergency") else None
        return Scenario(**d)


def _incident_from(inc: dict | None) -> Incident | None:
    if not inc:
        return None
    inc = dict(inc)
    inc["edges"] = tuple(inc.get("edges") or ())
    inc["tls"] = tuple(inc.get("tls") or ())
    return Incident(**inc)
