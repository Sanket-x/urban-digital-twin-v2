"""Reusable isolated microscopic validation runner, including queue and physical-quality diagnostics."""
from __future__ import annotations

import json
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import PROJECT_ROOT
from src.experiments.madrid_calibration import geh
from src.experiments.madrid_validation import sha256
from src.simulation.sumo_env import find_sumo


def run(net: Path, routes: Path, plan: Path, parameters: dict, out: Path, seed: int = 1) -> dict:
    step = 0.5
    if float(parameters.get("tau", 1)) < step:
        raise ValueError("Driver tau cannot be smaller than the simulation step")
    root = PROJECT_ROOT
    m = root / "experiments/madrid/milestones/m1_2026-11-03"
    target_path, sets_path = m / "targets/targets.csv", m / "targets/sets.json"
    sources = [net, routes, plan, target_path, sets_path, Path(__file__)]
    inputs = {str(p.relative_to(root)).replace("\\", "/"): sha256(p) for p in sources}
    out.mkdir(parents=True, exist_ok=True)
    result_path = out / "result.json"
    if result_path.exists():
        saved = json.loads(result_path.read_text())
        if saved["inputs"] != inputs or saved["parameters"] != parameters or saved["seed"] != seed:
            raise ValueError("Refusing to overwrite a different microscopic experiment")
        return saved
    vtypes = ET.Element("additional")
    ET.SubElement(vtypes, "vType", {"id": "DEFAULT_VEHTYPE", **{k: str(v) for k, v in parameters.items()},
                                   "actionStepLength": str(step)})
    vt = out / "vtype.add.xml"
    ET.ElementTree(vtypes).write(vt, encoding="utf-8", xml_declaration=True)
    add = out / "edgedata.add.xml"
    add.write_text('<additional><edgeData id="evaluation" period="900" file="sim_edgedata.xml" '
                   'excludeEmpty="true"/></additional>', encoding="utf-8")
    env = find_sumo()
    command = [str(env.binary("sumo")), "-n", str(net), "-r", str(routes), "-a",
               ",".join(str(p) for p in (vt, add, plan)), "-b", "0", "-e", "8100", "--step-length", str(step),
               "--time-to-teleport", "300", "--ignore-junction-blocker", "-1", "--time-to-impatience", "-1",
               "--collision.action", "warn", "--seed", str(seed), "--no-step-log", "--statistic-output", "stats.xml"]
    (out / "command.json").write_text(json.dumps(command, indent=2), encoding="utf-8")
    print(f"Starting queue experiment: {out.name}", flush=True)
    start = time.monotonic()
    with (out / "sumo.log").open("w", encoding="utf-8") as log:
        subprocess.run(command, cwd=out, stdout=log, stderr=subprocess.STDOUT, timeout=5400, check=True)
    flow, queue_seconds = {}, 0.0
    for iv in ET.parse(out / "sim_edgedata.xml").getroot().iter("interval"):
        if 3600 <= float(iv.get("begin")) < 7200:
            for e in iv.iter("edge"):
                eid = e.get("id")
                flow[eid] = flow.get(eid, 0) + float(e.get("entered", 0)) + float(e.get("departed", 0))
                queue_seconds += float(e.get("waitingTime", 0))
    obs = pd.read_csv(target_path)
    obs = obs[obs.k.between(4, 7)].groupby("edge")["count"].sum().rename("observed_vph")
    table = obs.reset_index()
    table["simulated_vph"] = table.edge.map(flow).fillna(0)
    sets = json.loads(sets_path.read_text())
    table["set"] = np.where(table.edge.isin(sets["calibration"]), "calibration",
                            np.where(table.edge.isin(sets["validation"]), "validation", "other"))
    table["geh"] = geh(table.simulated_vph, table.observed_vph)
    table.to_csv(out / "geh_by_edge.csv", index=False)
    stats = ET.parse(out / "stats.xml").getroot()
    vehicles, teleports, safety = stats.find("vehicles"), stats.find("teleports"), stats.find("safety")
    result = {"run": out.name, "seed": seed, "parameters": parameters, "inputs": inputs,
              "sumo_version": env.version, "seconds": time.monotonic() - start,
              "collision_events": int(safety.get("collisions")), "teleports": int(teleports.get("total")),
              "teleport_reasons": dict(teleports.attrib), "not_inserted": int(vehicles.get("waiting")),
              "still_running": int(vehicles.get("running")), "loaded": int(vehicles.get("loaded")),
              "peak_waiting_veh_h": queue_seconds / 3600,
              "scores": {s: {"roads": len(g), "geh_lt5_share": float((g.geh < 5).mean()),
                             "mae_vph": float(np.abs(g.simulated_vph - g.observed_vph).mean())}
                         for s, g in table[table["set"] != "other"].groupby("set")}}
    result_path.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Completed {out.name}: cal {result['scores']['calibration']['geh_lt5_share']:.1%}; "
          f"collisions {result['collision_events']}; teleports {result['teleports']}; "
          f"not inserted {result['not_inserted']}", flush=True)
    return result
