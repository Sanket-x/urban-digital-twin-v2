"""Calibrate the weather presets (src/simulation/vtypes.py) on a test signal.

For each preset the drivers' speed factor is reduced by the published free-flow
speed reduction, and the reaction time ``tau`` is scaled until the measured
queue-discharge (saturation) flow at a signalised stop line drops by the
published capacity reduction. Output: config/weather_calibration.json.

Test layout: a four-leg junction with a fixed-time signal; one approach carries
1400 veh/h, so a queue forms during every red. Discharge headways of queue
positions 4..14 are averaged over all cycles of three seeds.

    python scripts/calibrate_weather.py
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import src  # noqa: E402,F401  (DLL load order)
import numpy as np  # noqa: E402

from src.simulation.sumo_env import find_sumo, run_tool  # noqa: E402
from src.simulation.vtypes import LEGACY_CAR, WEATHER, WEATHER_CALIBRATION, vtype_attrs  # noqa: E402

SEEDS = (1, 2, 3)
HORIZON = 3600


def build_net(d: Path) -> Path:
    (d / "n.nod.xml").write_text(
        '<nodes><node id="A" x="0" y="0"/><node id="B" x="400" y="0" type="traffic_light"/>'
        '<node id="C" x="800" y="0"/><node id="D" x="400" y="400"/><node id="E" x="400" y="-400"/></nodes>')
    (d / "n.edg.xml").write_text(
        '<edges><edge id="AB" from="A" to="B" numLanes="1" speed="13.89"/>'
        '<edge id="BC" from="B" to="C" numLanes="1" speed="13.89"/>'
        '<edge id="DB" from="D" to="B" numLanes="1" speed="13.89"/>'
        '<edge id="BE" from="B" to="E" numLanes="1" speed="13.89"/></edges>')
    net = d / "test.net.xml"
    run_tool([find_sumo().binary("netconvert"), "--node-files", d / "n.nod.xml", "--edge-files", d / "n.edg.xml",
              "--output-file", net, "--no-turnarounds", "--tls.default-type", "static"])
    return net


def saturation_flow(net: Path, d: Path, attrs: dict, seed: int) -> tuple[float, int]:
    import libsumo as ts

    attrs = {k: v for k, v in attrs.items() if k != "id"}
    vt = " ".join(f'{k}="{v}"' for k, v in attrs.items())
    rf = d / "r.rou.xml"
    rf.write_text(f'<routes><vType id="t" {vt}/><route id="r" edges="AB BC"/>'
                  f'<flow id="f" type="t" route="r" begin="0" end="{HORIZON}" vehsPerHour="1400" '
                  f'departLane="best" departSpeed="max"/></routes>')
    ts.start([str(find_sumo().binary("sumo")), "-n", str(net), "-r", str(rf), "--seed", str(seed),
              "--step-length", "1.0", "--no-step-log", "--no-warnings", "--duration-log.disable"])
    tl = ts.trafficlight.getIDList()[0]
    idx = next(i for i, lk in enumerate(ts.trafficlight.getControlledLinks(tl)) if lk and lk[0][0] == "AB_0")
    prev, queue, crossed, heads = "r", [], {}, []
    while ts.simulation.getTime() < HORIZON:
        ts.simulationStep()
        t = ts.simulation.getTime()
        state = ts.trafficlight.getRedYellowGreenState(tl)[idx]
        if state in "Gg" and prev not in "Gg":
            ids = [v for v in ts.lane.getLastStepVehicleIDs("AB_0") if ts.vehicle.getSpeed(v) < 0.1]
            queue = sorted(ids, key=lambda v: -ts.vehicle.getLanePosition(v))
            crossed = {}
        if state not in "Gg" and prev in "Gg":
            times = [crossed.get(v) for v in queue]
            for k in range(4, min(len(times), 15)):
                if times[k] is not None and times[k - 1] is not None:
                    heads.append(times[k] - times[k - 1])
            queue = []
        for v in queue:
            if v not in crossed:
                try:
                    if ts.vehicle.getRoadID(v) != "AB":
                        crossed[v] = t
                except Exception:
                    crossed[v] = t
        prev = state
    ts.close()
    return (3600.0 / float(np.mean(heads)) if heads else float("nan")), len(heads)


def flow_for(net, d, base: dict, weather: str, mult: float) -> float:
    a = dict(base)
    w = WEATHER[weather]
    if weather != "clear":
        sf = float(a.get("speedFactor", "1.0")) * (1.0 - w.speed_reduction)
        a["speedFactor"] = f"{sf:.4f}"
        a["tau"] = f"{mult:.4f}"
    return float(np.mean([saturation_flow(net, d, a, s)[0] for s in SEEDS]))


def main() -> None:
    d = Path(tempfile.mkdtemp(prefix="udt_weather_"))
    net = build_net(d)
    base = {k: v for k, v in LEGACY_CAR.items() if k != "id"}
    clear = flow_for(net, d, base, "clear", 1.0)
    print(f"clear-weather saturation flow: {clear:.0f} veh/h")
    out = {"generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "method": "queue-discharge headways (positions 4-14) at a fixed-time signal, 1 s steps, seeds "
                     f"{list(SEEDS)}; legacy car type", "clear_saturation_flow_veh_h": round(clear, 1),
           "presets": {}}
    for wid, w in WEATHER.items():
        if wid == "clear":
            continue
        target = clear * (1.0 - w.capacity_reduction)
        lo, hi = 1.0, 2.5
        f_lo = flow_for(net, d, base, wid, lo)
        if f_lo <= target:                      # speed reduction alone already enough
            mult, f = lo, f_lo
        else:
            for _ in range(10):
                mid = (lo + hi) / 2
                f_mid = flow_for(net, d, base, wid, mid)
                if f_mid > target:
                    lo = mid
                else:
                    hi = mid
            mult = (lo + hi) / 2
            f = flow_for(net, d, base, wid, mult)
        # check with the mixed-traffic car type
        mixed = {k: v for k, v in vtype_attrs("car").items() if k not in ("id", "color", "emissionClass")}
        clear_m = flow_for(net, d, mixed, "clear", 1.0)
        f_m = flow_for(net, d, mixed, wid, mult)
        out["presets"][wid] = {"tau_multiplier": round(mult, 4), "speed_reduction": w.speed_reduction,
                               "capacity_reduction_target": w.capacity_reduction,
                               "capacity_reduction_achieved": round(1 - f / clear, 4),
                               "capacity_reduction_mixed_car_type": round(1 - f_m / clear_m, 4),
                               "source": w.source}
        print(f"{wid}: tau x{mult:.3f} -> capacity {100 * (1 - f / clear):.1f} % (target "
              f"{100 * w.capacity_reduction:.1f} %; mixed-car check {100 * (1 - f_m / clear_m):.1f} %)")
    WEATHER_CALIBRATION.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("wrote", WEATHER_CALIBRATION)


if __name__ == "__main__":
    main()
