"""Vehicle types, traffic mixes and weather adjustments.

ASSUMPTIONS (documented in docs/FEATURES_V2.md and docs/DATASET_INVENTORY.md):

* The mixed-traffic vehicle types use SUMO vehicle classes with dimensions and
  speeds chosen to resemble Indian urban vehicles (two-wheeler, car, auto-
  rickshaw, bus, truck/LCV). They are NOT calibrated to measurements.
* Emission classes are European HBEFA4 classes used as proxies (SUMO has no
  Indian / CNG three-wheeler classes). Emission totals are therefore indicative.
* Mix shares come from ``config/default.yaml`` (``vehicle_mix``) and are
  placeholders until field counts are available.

Weather presets are taken from published freeway studies (see ``WEATHER``):
free-flow-speed reductions are applied through the drivers' speed factor and
capacity reductions through a longer reaction time ``tau``. The ``tau``
multipliers are calibrated by ``scripts/calibrate_weather.py`` so that the
queue-discharge (saturation) flow at a signal drops by the published capacity
reduction; results are stored in ``config/weather_calibration.json``.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from src.config import PROJECT_ROOT

WEATHER_CALIBRATION = PROJECT_ROOT / "config" / "weather_calibration.json"

# SUMO vType attributes per vehicle class (ASSUMED values, see module docstring).
VTYPES: dict[str, dict[str, str]] = {
    "car": {"vClass": "passenger", "length": "4.3", "width": "1.75", "minGap": "2.5", "accel": "2.6",
            "decel": "4.5", "sigma": "0.5", "maxSpeed": "33.33", "speedDev": "0.1",
            "emissionClass": "HBEFA4/PC_petrol_Euro-6ab", "color": "34,211,238"},
    "two_wheeler": {"vClass": "motorcycle", "length": "1.9", "width": "0.75", "minGap": "1.0", "accel": "2.8",
                    "decel": "5.0", "sigma": "0.5", "maxSpeed": "19.44", "speedDev": "0.1",
                    "latAlignment": "arbitrary", "minGapLat": "0.3", "maxSpeedLat": "1.0",
                    "emissionClass": "HBEFA4/MC_4S_le250cc_Euro-3", "color": "250,204,21"},
    "auto": {"vClass": "passenger", "length": "2.6", "width": "1.3", "minGap": "1.5", "accel": "1.2",
             "decel": "3.5", "sigma": "0.6", "maxSpeed": "13.89", "speedDev": "0.1",
             "latAlignment": "arbitrary", "minGapLat": "0.4", "maxSpeedLat": "0.8",
             "guiShape": "passenger/hatchback", "emissionClass": "HBEFA4/MC_4S_le250cc_Euro-3",
             "color": "132,204,22"},
    "bus": {"vClass": "bus", "length": "11.0", "width": "2.5", "minGap": "2.5", "accel": "1.0", "decel": "3.5",
            "sigma": "0.5", "maxSpeed": "16.67", "speedDev": "0.05", "color": "249,115,22"},
    "truck": {"vClass": "truck", "length": "7.5", "width": "2.4", "minGap": "2.5", "accel": "1.0", "decel": "3.5",
              "sigma": "0.5", "maxSpeed": "16.67", "speedDev": "0.05", "color": "167,139,250"},
    "ambulance": {"vClass": "emergency", "length": "5.5", "width": "2.0", "minGap": "2.0", "accel": "2.6",
                  "decel": "4.5", "sigma": "0.2", "maxSpeed": "22.22", "speedFactor": "1.25", "speedDev": "0.0",
                  "guiShape": "emergency", "color": "244,63,94"},
}
# The original single vehicle type (scenarios with vehicle_mix = car_only), unchanged.
LEGACY_CAR = {"id": "car", "vClass": "passenger", "accel": "2.6", "decel": "4.5", "sigma": "0.5", "length": "5.0",
              "minGap": "2.5", "maxSpeed": "33.33", "carFollowModel": "Krauss"}
# Integer codes used in the binary trajectory stream (frontend colours vehicles by type).
TYPE_CODES = {"car": 0, "two_wheeler": 1, "auto": 2, "bus": 3, "truck": 4, "ambulance": 5}

# Lateral resolution (m) of SUMO's sub-lane model, used for mixed traffic so that
# two-wheelers and autos can share and filter between lanes.
SUBLANE_RESOLUTION = 0.8


@dataclass(frozen=True)
class WeatherPreset:
    id: str
    label: str
    speed_reduction: float           # relative free-flow speed reduction
    capacity_reduction: float        # relative capacity (saturation-flow) reduction
    source: str


WEATHER: dict[str, WeatherPreset] = {
    "clear": WeatherPreset("clear", "Clear", 0.0, 0.0, "reference"),
    "light_rain": WeatherPreset(
        "light_rain", "Light rain", 0.03, 0.02,
        "speed: Hranac et al. (2006), FHWA, light rain -2 to -3.6 %; capacity: HCM 2010 Exh. 10-15, "
        "rain <= 0.10 in/h, average -2.01 %"),
    "heavy_rain": WeatherPreset(
        "heavy_rain", "Heavy rain", 0.06, 0.14,
        "speed: SHRP 2-L08 factor 0.94 at 55 mi/h (heavy rain > 0.25 in/h); capacity: HCM 2010 Exh. 10-15, "
        "rain > 0.25 in/h, average -14.13 %"),
    "fog": WeatherPreset(
        "fog", "Dense fog", 0.05, 0.105,
        "speed: SHRP 2-L08 factor 0.95 at 55 mi/h (visibility < 0.25 mi); capacity: HCM 2010 Exh. 10-15, "
        "visibility < 0.25 mi, -10.49 %"),
}


def weather_calibration() -> dict[str, dict]:
    if WEATHER_CALIBRATION.exists():
        return json.loads(WEATHER_CALIBRATION.read_text(encoding="utf-8")).get("presets", {})
    return {}


def tau_multiplier(weather: str) -> float:
    """Reaction-time multiplier that reproduces the preset's capacity reduction (calibrated)."""
    if weather == "clear":
        return 1.0
    cal = weather_calibration().get(weather)
    if cal is None:
        raise RuntimeError(f"weather '{weather}' is not calibrated; run python scripts/calibrate_weather.py")
    return float(cal["tau_multiplier"])


def vtype_attrs(type_id: str, weather: str = "clear", tau_mult: float | None = None) -> dict[str, str]:
    """SUMO vType attributes for ``type_id`` under ``weather``."""
    a = {"id": type_id, **VTYPES[type_id]}
    a["color"] = ",".join(str(round(int(c) / 255, 3)) for c in a["color"].split(","))
    w = WEATHER[weather]
    if weather != "clear":
        sf = float(a.get("speedFactor", "1.0")) * (1.0 - w.speed_reduction)
        a["speedFactor"] = f"{sf:.4f}"
        mult = tau_multiplier(weather) if tau_mult is None else tau_mult
        a["tau"] = f"{1.0 * mult:.4f}"
    return a


def mix_shares(cfg_raw: dict, mix: str) -> dict[str, float]:
    """Normalised type shares of a named mix from the configuration."""
    if mix == "car_only":
        return {"car": 1.0}
    shares = (cfg_raw.get("vehicle_mix") or {}).get(mix)
    if not shares:
        raise ValueError(f"vehicle mix '{mix}' is not defined in the configuration")
    bad = [k for k in shares if k not in VTYPES or k == "ambulance"]
    if bad:
        raise ValueError(f"unknown vehicle types in mix '{mix}': {bad}")
    total = float(sum(shares.values()))
    if total <= 0:
        raise ValueError(f"vehicle mix '{mix}' has no positive shares")
    return {k: float(v) / total for k, v in shares.items() if v > 0}


def occupancy(cfg_raw: dict) -> dict[str, float]:
    """ASSUMED persons per vehicle (configuration ``occupancy``)."""
    occ = cfg_raw.get("occupancy") or {}
    return {k: float(occ.get(k, 1.0)) for k in VTYPES}


def type_of(vehicle_id: str) -> str:
    """Vehicle type encoded in generated vehicle ids (``<type>.<n>``); legacy ids are cars."""
    head = vehicle_id.split(".", 1)[0]
    return head if head in VTYPES else "car"


def calibration_path() -> Path:
    return WEATHER_CALIBRATION
