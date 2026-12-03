"""Configuration loading and validation.

The configuration lives in ``config/default.yaml``. It is loaded into plain
dataclasses so that the rest of the code base can rely on validated, typed
values instead of raw dictionaries.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default.yaml"


class ConfigError(ValueError):
    """Raised when a configuration value is missing or invalid."""


@dataclass(frozen=True)
class SignalRule:
    min_legs: int
    min_major_legs: int
    major_types: tuple[str, ...]
    min_incoming: int = 3


@dataclass(frozen=True)
class StudyArea:
    id: str
    name: str
    bbox: tuple[float, float, float, float]
    osm_api_url: str
    raw_osm: Path
    clipped_osm: Path
    typemap: Path
    lefthand: bool
    road_types: tuple[str, ...]
    signal_rule: SignalRule
    junctions_join_dist: float = 10.0
    tls_join_dist: float = 20.0          # 0 = keep every signalised junction as its own program
    signal_source: str = "rule"          # "rule": place signals by signal_rule; "osm": OSM-tagged signals only
    junctions_minimal_shape: bool = False  # netconvert --junctions.minimal-shape (no near-zero edges between big junctions)
    osm_signal_radius: float = 0.0       # m; signal_source "osm": also signalise junctions this close to an OSM signal (0 = off)
    places_osm: Path | None = None       # OSM extract with buildings and places (default: raw_osm)
    osm_turn_lanes: bool = False         # netconvert --osm.turn-lanes: lane-to-lane turns from OSM turn:lanes tags
    osm_infer_lanes: bool = False        # copy a missing lanes tag from other segments of the same street
    city_signals: Path | None = None     # city signal-head file (Madrid open data): signalise junctions it has and OSM lacks
    city_signal_radius: float = 20.0     # m; a junction this close to a head of an unmatched city crossing gets a signal
    mall_words: tuple[str, ...] = ("mall", "plaza")  # name words that mark a mall ("plaza" is a square in Spanish)


@dataclass(frozen=True)
class SimulationSettings:
    step_length: float
    demand_duration: int
    max_duration: int
    time_to_teleport: int
    edgedata_period: int
    sample_period: int


@dataclass(frozen=True)
class DemandSettings:
    levels: dict[str, int]
    profiles: dict[str, str]
    fringe_factor: float
    min_trip_distance: float
    peak_profile: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class SignalSettings:
    min_green: int
    yellow: int
    cycle_bounds: tuple[int, int]


@dataclass(frozen=True)
class TrafficPackage:
    id: str
    label: str
    start: float          # clock hour shown to the user
    hours: float


@dataclass(frozen=True)
class TrafficDay:
    weekday: tuple[float, ...]
    weekend: tuple[float, ...]
    peak_vph: dict[str, int]
    warmup_min: int
    packages: tuple[TrafficPackage, ...]

    def curve(self, day_type: str) -> tuple[float, ...]:
        return self.weekend if day_type == "weekend" else self.weekday


@dataclass(frozen=True)
class Paths:
    networks_dir: Path
    experiments_dir: Path
    registry_db: Path
    models_dir: Path
    reports_dir: Path
    synthetic_dir: Path


@dataclass(frozen=True)
class AppConfig:
    paths: Paths
    study_area: StudyArea
    simulation: SimulationSettings
    demand: DemandSettings
    signals: SignalSettings
    seeds: dict[str, tuple[int, ...]]
    traffic_day: TrafficDay | None = None
    raw: dict[str, Any] = field(repr=False, compare=False, default_factory=dict)
    source: str = ""                     # path of the YAML file this config was loaded from
    overrides: dict[str, Any] = field(repr=False, compare=False, default_factory=dict)

    def network_dir(self, network_id: str) -> Path:
        return self.paths.networks_dir / network_id

    def models_dir_for(self, network_id: str | None = None) -> Path:
        """Forecasting models of a network: ``models_dir`` for this config's own study area, else a
        sub-folder named after the network (models are trained per network)."""
        nid = network_id or self.study_area.id
        return self.paths.models_dir if nid == self.study_area.id else self.paths.models_dir / nid

    def demand_label(self, network_id: str | None = None) -> str:
        """How the simulated demand of a network was made (for model metadata and reports)."""
        if (self.network_dir(network_id or self.study_area.id) / "observed_demand.json").exists():
            return "demand estimated from real detector counts (not yet calibrated)"
        return "synthetic demand"

    def tables_dir_for(self, network_id: str | None = None) -> Path:
        """Experiment tables of a network (same convention as ``models_dir_for``)."""
        nid = network_id or self.study_area.id
        base = self.paths.reports_dir if nid == self.study_area.id else self.paths.reports_dir / nid
        return base / "tables"


def _abs(p: str | Path, root: Path) -> Path:
    p = Path(p)
    return p if p.is_absolute() else (root / p)


def _require(d: dict, key: str, ctx: str) -> Any:
    if key not in d or d[key] is None:
        raise ConfigError(f"Missing configuration key '{ctx}.{key}'")
    return d[key]


def validate_bbox(bbox: Any) -> tuple[float, float, float, float]:
    """Validate a WGS84 bounding box ``[lon_min, lat_min, lon_max, lat_max]``."""
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        raise ConfigError("bbox must be a list of 4 numbers [lon_min, lat_min, lon_max, lat_max]")
    try:
        lon0, lat0, lon1, lat1 = (float(v) for v in bbox)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"bbox contains non-numeric values: {bbox}") from exc
    if not (-180 <= lon0 < lon1 <= 180 and -90 <= lat0 < lat1 <= 90):
        raise ConfigError(f"bbox is not a valid lon/lat rectangle: {bbox}")
    # Keep the study area small enough for a laptop and for the OSM API (<0.25 deg^2).
    if (lon1 - lon0) * (lat1 - lat0) > 0.01:
        raise ConfigError("bbox is too large for this prototype (area > 0.01 deg^2, roughly 100 km^2)")
    return lon0, lat0, lon1, lat1


def load_config(path: str | Path | None = None, overrides: dict | None = None,
                root: Path = PROJECT_ROOT) -> AppConfig:
    """Load, merge overrides into, and validate the YAML configuration."""
    path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not path.exists():
        raise ConfigError(f"Configuration file not found: {path}")
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    if overrides:
        raw = _deep_merge(raw, overrides)

    p = _require(raw, "paths", "root")
    paths = Paths(**{k: _abs(_require(p, k, "paths"), root) for k in
                     ("networks_dir", "experiments_dir", "registry_db", "models_dir", "reports_dir",
                      "synthetic_dir")})

    sa = _require(raw, "study_area", "root")
    sr = _require(sa, "signal_rule", "study_area")
    signal_rule = SignalRule(int(sr["min_legs"]), int(sr["min_major_legs"]), tuple(sr["major_types"]),
                             int(sr.get("min_incoming", 3)))
    if signal_rule.min_legs < 3 or signal_rule.min_major_legs > signal_rule.min_legs + 2:
        raise ConfigError("signal_rule.min_legs must be >= 3")
    study_area = StudyArea(
        id=str(_require(sa, "id", "study_area")),
        name=str(_require(sa, "name", "study_area")),
        bbox=validate_bbox(_require(sa, "bbox", "study_area")),
        osm_api_url=str(_require(sa, "osm_api_url", "study_area")),
        raw_osm=_abs(_require(sa, "raw_osm", "study_area"), root),
        clipped_osm=_abs(_require(sa, "clipped_osm", "study_area"), root),
        typemap=_abs(_require(sa, "typemap", "study_area"), root),
        lefthand=bool(sa.get("lefthand", False)),
        road_types=tuple(_require(sa, "road_types", "study_area")),
        signal_rule=signal_rule,
        junctions_join_dist=float(sa.get("junctions_join_dist", 10.0)),
        tls_join_dist=float(sa.get("tls_join_dist", 20.0)),
        signal_source=str(sa.get("signal_source", "rule")),
        junctions_minimal_shape=bool(sa.get("junctions_minimal_shape", False)),
        osm_signal_radius=float(sa.get("osm_signal_radius", 0.0)),
        places_osm=_abs(sa["places_osm"], root) if sa.get("places_osm") else None,
        osm_turn_lanes=bool(sa.get("osm_turn_lanes", False)),
        osm_infer_lanes=bool(sa.get("osm_infer_lanes", False)),
        city_signals=_abs(sa["city_signals"], root) if sa.get("city_signals") else None,
        city_signal_radius=float(sa.get("city_signal_radius", 20.0)),
        mall_words=tuple(str(w).lower() for w in sa.get("mall_words", ("mall", "plaza"))),
    )
    if not (0 < study_area.junctions_join_dist <= 60 and 0 <= study_area.tls_join_dist <= 100):
        raise ConfigError("junctions_join_dist must be in (0, 60] m and tls_join_dist in [0, 100] m")
    if study_area.signal_source not in ("rule", "osm"):
        raise ConfigError("study_area.signal_source must be 'rule' or 'osm'")
    if not study_area.road_types:
        raise ConfigError("study_area.road_types must not be empty")

    s = _require(raw, "simulation", "root")
    sim = SimulationSettings(
        step_length=float(s["step_length"]), demand_duration=int(s["demand_duration"]),
        max_duration=int(s["max_duration"]), time_to_teleport=int(s["time_to_teleport"]),
        edgedata_period=int(s["edgedata_period"]), sample_period=int(s["sample_period"]))
    if sim.step_length <= 0 or sim.step_length > 5:
        raise ConfigError("simulation.step_length must be in (0, 5] seconds")
    if sim.demand_duration <= 0 or sim.max_duration < sim.demand_duration:
        raise ConfigError("simulation.max_duration must be >= demand_duration > 0")

    d = _require(raw, "demand", "root")
    levels = {str(k): int(v) for k, v in _require(d, "levels", "demand").items()}
    if not levels or any(v <= 0 for v in levels.values()):
        raise ConfigError("demand.levels must contain positive vehicles-per-hour values")
    profile = tuple((float(a), float(b)) for a, b in d.get("peak_profile", [[0, 1], [1, 1]]))
    if profile[0][0] != 0.0 or profile[-1][0] != 1.0 or any(m < 0 for _, m in profile):
        raise ConfigError("demand.peak_profile must span t=0..1 with non-negative multipliers")
    profiles = {k: str(d.get("profiles", {}).get(k, "uniform")) for k in levels}
    if any(v not in ("uniform", "peaked") for v in profiles.values()):
        raise ConfigError("demand.profiles values must be 'uniform' or 'peaked'")
    demand = DemandSettings(levels=levels, profiles=profiles, fringe_factor=float(d["fringe_factor"]),
                            min_trip_distance=float(d["min_trip_distance"]), peak_profile=profile)

    g = _require(raw, "signals", "root")
    signals = SignalSettings(min_green=int(g["min_green"]), yellow=int(g["yellow"]),
                             cycle_bounds=(int(g["cycle_bounds"][0]), int(g["cycle_bounds"][1])))
    if not (0 < signals.cycle_bounds[0] < signals.cycle_bounds[1]):
        raise ConfigError("signals.cycle_bounds must be increasing positive values")

    seeds = {k: tuple(int(x) for x in v) for k, v in _require(raw, "seeds", "root").items()}
    for a, b in (("train", "test"), ("validation", "test"), ("ml_train", "ml_test"),
                 ("ml_validation", "ml_test"), ("ml_train", "ml_validation"), ("ml_train", "test"),
                 ("train_robust", "test"), ("train_robust", "test_b"), ("test", "test_b")):
        overlap = set(seeds.get(a, ())) & set(seeds.get(b, ()))
        if overlap:
            raise ConfigError(f"{a} and {b} seeds overlap: {sorted(overlap)}")

    traffic_day = _traffic_day(raw.get("traffic_day"))
    for mix, shares in (raw.get("vehicle_mix") or {}).items():
        if not isinstance(shares, dict) or not shares or any(float(v) < 0 for v in shares.values()):
            raise ConfigError(f"vehicle_mix.{mix} must map vehicle types to non-negative shares")

    return AppConfig(paths=paths, study_area=study_area, simulation=sim, demand=demand,
                     signals=signals, seeds=seeds, traffic_day=traffic_day, raw=raw, source=str(path),
                     overrides=overrides or {})


def _traffic_day(td: dict | None) -> TrafficDay | None:
    if not td:
        return None
    curves = {}
    for k in ("weekday", "weekend"):
        c = tuple(float(v) for v in _require(td, k, "traffic_day"))
        if len(c) != 24 or any(v < 0 for v in c) or max(c) <= 0:
            raise ConfigError(f"traffic_day.{k} must contain 24 non-negative hourly multipliers")
        curves[k] = c
    packages = tuple(TrafficPackage(str(p["id"]), str(p["label"]), float(p["start"]), float(p["hours"]))
                     for p in td.get("packages", []))
    for pk in packages:
        if not (0 <= pk.start < 24 and 0 < pk.hours <= 24):
            raise ConfigError(f"traffic_day package '{pk.id}' needs start in [0, 24) and 0 < hours <= 24")
    peak = {str(k): int(v) for k, v in (td.get("peak_vph") or {}).items()}
    if not peak or any(v <= 0 for v in peak.values()):
        raise ConfigError("traffic_day.peak_vph must give a positive rate per vehicle mix")
    return TrafficDay(weekday=curves["weekday"], weekend=curves["weekend"], peak_vph=peak,
                      warmup_min=int(td.get("warmup_min", 30)), packages=packages)


def _deep_merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out
